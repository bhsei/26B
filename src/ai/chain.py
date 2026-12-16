"""Fallback chain over several providers (AI plan, failure modes F-05 to F-08, F-16, F-17).

Order matters: the first provider that is not cooling down, not over its daily cap and
not switched off by the circuit breaker gets the request. Daily counts and cooldowns
are kept in a small JSON file so separate runs of the scripts share the same quota view.

Timing (remaining work plan, WP3): one deadline covers all attempts of a request, and
one attempt gets at most `attempt_s` and never more than the time left. The backend
runs requests in a thread pool, so the shared counters are changed under a lock; the
lock is never held during a model call.
"""

import json
import os
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import time

from src.ai.providers import ModelRetired, ProviderError, RateLimited, Request, Result

# Gemini resets daily quotas at midnight Pacific time. A fixed UTC-8 is used because
# Windows Python has no time-zone database by default; in summer the reset is seen
# one hour late, which only makes the cap more careful.
QUOTA_DAY = timezone(timedelta(hours=-8))
DEFAULT_COOLDOWN_S = 60.0
DEADLINE_S = 20.0  # all attempts of one request; provisional until the W9 latencies
ATTEMPT_S = 10.0
MIN_ATTEMPT_S = 1.0  # with less time left, a call cannot finish
FAILURES_BEFORE_PAUSE = 3
PAUSE_S = 300.0

# Order from docs/testing/AI_Evaluation_Report.md (2026-12-16, provisional until the
# team checks the gate rows). The second entry uses another vendor and key, because only
# two 10 s attempts fit in the 20 s deadline (SAD RK-01). Hosted models only: a local
# model cannot answer inside the deadline and is added by hand with --order.
# Shared by src/ai/suggest.py and the backend (AI_PROVIDER=chain).
DEFAULT_ORDER = (
    "gemini:gemini-3.5-flash-lite,nvidia:qwen/qwen4-35b-a3b@text,"
    "gemini:gemini-3.1-flash-lite"
)
DEFAULT_DAILY_CAP = 16  # 80 % of the measured 20 per day, so a demo never hits the limit


def quota_day(now: float) -> str:
    return datetime.fromtimestamp(now, QUOTA_DAY).date().isoformat()


def next_quota_day(now: float) -> float:
    day = datetime.fromtimestamp(now, QUOTA_DAY).date() + timedelta(days=1)
    return datetime(day.year, day.month, day.day, tzinfo=QUOTA_DAY).timestamp()


class UsageStore:
    """{"day": "...", "counts": {name: n}, "cooldown_until": {name: epoch}} on disk."""

    def __init__(self, path: Path | None):
        self.path = path
        self.data = {"day": "", "counts": {}, "cooldown_until": {}}
        self.load()

    def load(self) -> None:
        if self.path and self.path.exists():
            try:
                self.data.update(json.loads(self.path.read_text(encoding="utf-8")))
            except (ValueError, OSError):
                pass  # A broken file only loses today's counts.

    def roll(self, now: float) -> None:
        if self.data["day"] != quota_day(now):
            self.data["day"] = quota_day(now)
            self.data["counts"] = {}

    def count(self, name: str) -> int:
        return self.data["counts"].get(name, 0)

    def add(self, name: str) -> None:
        # An evaluation run and the scripts may use the file at the same time: read the
        # other program's counts again before writing, so they are not overwritten.
        day = self.data["day"]
        self.load()
        if self.data["day"] != day:
            self.data["day"] = day
            self.data["counts"] = {}
        self.data["counts"][name] = self.count(name) + 1
        self.save()

    def cooldown_until(self, name: str) -> float:
        return self.data["cooldown_until"].get(name, 0.0)

    def cool_down(self, name: str, until: float) -> None:
        day, counts = self.data["day"], self.data["counts"]
        self.load()
        if self.data["day"] != day:
            self.data["day"], self.data["counts"] = day, counts
        self.data["cooldown_until"][name] = until
        self.save()

    def save(self) -> None:
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            # Write a full copy and swap it in, so a crash never leaves half a file.
            temp = self.path.with_name(self.path.name + ".tmp")
            temp.write_text(json.dumps(self.data, indent=1), encoding="utf-8")
            os.replace(temp, self.path)


@dataclass
class Entry:
    provider: object
    daily_cap: int | None = None  # None: no local cap (Ollama)
    attempt_s: float | None = None  # None: the chain's limit; a local model needs more
    failures: int = 0
    paused_until: float = 0.0
    retired: bool = False  # the model answered 404; kept off until the app restarts

    @property
    def name(self) -> str:
        return self.provider.name

    @property
    def quota(self) -> str:
        # The text-only form of a model uses the same vendor quota as the model itself.
        return self.provider.name.removesuffix("@text")


@dataclass
class Attempt:
    provider: str
    outcome: str  # "ok", "skipped: ...", or the error message


@dataclass
class ChainResult:
    result: Result
    attempts: list[Attempt] = field(default_factory=list)


class AllProvidersFailed(Exception):
    def __init__(self, attempts: list[Attempt], deadline_reached: bool = False):
        super().__init__("No provider could generate suggestions.")
        self.attempts = attempts
        self.deadline_reached = deadline_reached


class ProviderChain:
    def __init__(
        self,
        entries: list[Entry],
        usage: UsageStore,
        budget_s: float = DEADLINE_S,
        clock=time,
        attempt_s: float = ATTEMPT_S,
    ):
        self.entries = entries
        self.usage = usage
        self.budget_s = budget_s
        self.attempt_s = attempt_s
        self.clock = clock
        self.lock = threading.Lock()

    def skip_reason(self, entry: Entry, now: float) -> str:
        if entry.retired:
            return "skipped: model retired (HTTP 404)"
        if self.usage.cooldown_until(entry.quota) > now:
            wait = self.usage.cooldown_until(entry.quota) - now
            return f"skipped: quota cooldown, {wait:.0f} s left"
        if entry.daily_cap is not None and self.usage.count(entry.quota) >= entry.daily_cap:
            return f"skipped: local daily cap {entry.daily_cap} reached"
        if entry.paused_until > now:
            return "skipped: paused after repeated failures"
        return ""

    def reserve(self, entry: Entry, now: float) -> str:
        """Check the entry and count the call in one step, so parallel requests cannot
        pass the daily cap together. Returns the reason to skip, or ""."""
        with self.lock:
            self.usage.roll(now)
            reason = self.skip_reason(entry, now)
            # Count before calling: a failed request still uses the provider's quota.
            if not reason and entry.daily_cap is not None:
                self.usage.add(entry.quota)
            return reason

    def generate(self, request: Request) -> ChainResult:
        start = self.clock()
        attempts = []
        deadline_reached = False
        for entry in self.entries:
            now = self.clock()
            left = self.budget_s - (now - start)
            if left < MIN_ATTEMPT_S:
                deadline_reached = True
                attempts.append(Attempt(entry.name, "skipped: deadline reached"))
                continue
            reason = self.reserve(entry, now)
            if reason:
                attempts.append(Attempt(entry.name, reason))
                continue
            limit = min(entry.attempt_s or self.attempt_s, left)
            try:
                result = entry.provider.generate(request, timeout_s=limit)
            except RateLimited as error:
                # No retry loop on 429: wait out the delay and use the next provider now.
                now = self.clock()
                if error.daily:
                    until = next_quota_day(now)
                else:
                    until = now + (error.retry_after_s or DEFAULT_COOLDOWN_S)
                with self.lock:
                    self.usage.cool_down(entry.quota, until)
                attempts.append(Attempt(entry.name, str(error)))
                continue
            except ModelRetired as error:
                # Not a passing failure: retrying would only spend the daily cap (INC-37).
                with self.lock:
                    entry.retired = True
                attempts.append(Attempt(entry.name, str(error)))
                continue
            except Exception as error:  # noqa: BLE001 - one broken model must not stop the chain
                with self.lock:
                    entry.failures += 1
                    if entry.failures >= FAILURES_BEFORE_PAUSE:
                        entry.paused_until = self.clock() + PAUSE_S
                        entry.failures = 0
                # Only our own errors have a text that is safe to show.
                if isinstance(error, ProviderError):
                    text = str(error)
                else:
                    text = f"{entry.name}: unexpected error ({type(error).__name__})"
                attempts.append(Attempt(entry.name, text))
                continue
            with self.lock:
                entry.failures = 0
            # The connection phase has its own limit, so an answer can arrive a little
            # late. The contract is one deadline, so a late answer is not used.
            if self.clock() - start > self.budget_s:
                deadline_reached = True
                attempts.append(Attempt(entry.name, "answered after the deadline"))
                break
            attempts.append(Attempt(entry.name, "ok"))
            return ChainResult(result, attempts)
        # Never fall back to mock templates: they would look like a real AI answer.
        raise AllProvidersFailed(attempts, deadline_reached)

    def status(self) -> list[str]:
        now = self.clock()
        with self.lock:
            self.usage.roll(now)
        lines = []
        for entry in self.entries:
            cap = (
                "no cap"
                if entry.daily_cap is None
                else f"{self.usage.count(entry.quota)}/{entry.daily_cap}"
            )
            state = self.skip_reason(entry, now) or "ready"
            lines.append(f"{entry.name:34} {cap:>8}  {state}")
        return lines
