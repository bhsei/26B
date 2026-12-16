"""Run the evaluation cases on one model and record every call (evaluation plan, L2).

Run from the repository root:
    python -m src.ai.evaluate --model gemini:gemini-3.5-flash-lite
    python -m src.ai.evaluate --model gemini:gemini-3.5-flash --daily-cap 16   # stops at the cap
    python -m src.ai.evaluate --model openrouter:google/gemma-4-31b-it:free --set full
    python -m src.ai.evaluate --model dry:echo                    # no network, checks the tooling

One model at a time, never the fallback chain, so each model gets its own score. The
run can be stopped and started again: calls that already have an answer in the output
file are skipped, failed calls are tried again. One JSON line per call goes to
ai_data/eval/runs/<model>.jsonl (git-ignored). A line never holds a key or an image,
only the image hash. Only the synthetic cases and drawn photos are sent.
"""

import argparse
import hashlib
import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path

from src.ai import eval_photos
from src.ai.chain import UsageStore
from src.ai.gemini_common import PROMPT_VERSION, ROOT, save_records
from src.ai.providers import ProviderError, RateLimited, Request, make_result
from src.ai.registry import MissingKey, UnknownSpec, build_provider, is_local

CASES_FILE = ROOT / "tests" / "ai_eval" / "cases.json"
RUNS = ROOT / "ai_data" / "eval" / "runs"
MAX_WAIT_S = 120.0  # a longer per-minute wait means something else is wrong
RETRIES = 2
STOP_AFTER_FAILED_CASES = 5


class DryProvider:
    """Offline stand-in: fixed sentences built from the input, to test the tooling only."""

    name = "dry:echo"

    def generate(self, request: Request, timeout_s: float | None = None):
        wish = request.intention or " ".join(request.symbols)
        sentences = [f"I would like {wish}, please.", f"{wish}, please.", f"Could I have {wish}?"]
        text = json.dumps({"sentences": sentences if wish.strip() else []})
        return make_result(
            request, text, image_analyzed=request.jpeg is not None, provider=self.name
        )


def load_cases(which: str = "core", ids: list[str] | None = None) -> list[dict]:
    cases = json.loads(CASES_FILE.read_text(encoding="utf-8"))["cases"]
    if ids:
        return [c for c in cases if c["id"] in ids]
    return [c for c in cases if which == "full" or c["core"]]


def run_file(spec: str, folder: Path = RUNS) -> Path:
    return folder / (re.sub(r"[^A-Za-z0-9.-]+", "_", spec).strip("_") + ".jsonl")


def read_records(path: Path) -> list[dict]:
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def answered(records: list[dict]) -> dict[tuple[str, int], dict]:
    """Latest successful record per (case, round) made with the current prompt."""
    done = {}
    for record in records:
        if record["status"] == "ok" and record["prompt_version"] == PROMPT_VERSION:
            done[(record["case_id"], record["round"])] = record
    return done


def calls_of(case: dict) -> list[tuple[str, int]]:
    return [(case["id"], n) for n in range(1, case.get("rounds", 1) + 1)]


class Runner:
    def __init__(
        self,
        provider,
        spec: str,
        out: Path,
        usage: UsageStore,
        daily_cap: int | None,
        pace_s: float,
        timeout_s: float,
        photo=eval_photos.jpeg,
        sleep=time.sleep,
        clock=time.time,
    ):
        self.provider = provider
        self.spec = spec
        self.out = out
        self.usage = usage
        self.daily_cap = daily_cap
        self.pace_s = pace_s
        self.timeout_s = timeout_s
        self.photo = photo
        self.sleep = sleep
        self.clock = clock
        self.run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        self.calls = 0
        self.last_call = 0.0
        self.stop_reason = ""

    def over_cap(self) -> bool:
        self.usage.roll(self.clock())
        return self.daily_cap is not None and self.usage.count(self.provider.name) >= self.daily_cap

    def call(self, case: dict, round_number: int, avoid: list[str]) -> dict:
        """One model call, paced under the per-minute limit; always returns a record."""
        jpeg = self.photo(case["photo"]) if case["photo"] else None
        request = Request(
            symbols=case["symbols"],
            intention=case["intention"],
            scene_hint=case["scene_hint"],
            avoid=avoid,
            jpeg=jpeg,
            examples=case.get("examples", []),
        )
        wait = self.last_call + self.pace_s - self.clock()
        if self.calls and wait > 0:
            self.sleep(wait)
        record = {
            "run_id": self.run_id,
            "time_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "case_id": case["id"],
            "round": round_number,
            "provider": self.spec,
            "model": self.provider.name,
            "prompt_version": PROMPT_VERSION,
            "settings": {"timeout_s": self.timeout_s, "pace_s": self.pace_s},
            "cold": self.calls == 0,
            "photo": case["photo"],
            "image_sha256": hashlib.sha256(jpeg).hexdigest() if jpeg else None,
            "avoid": avoid,
        }
        self.calls += 1
        self.last_call = self.clock()
        if self.daily_cap is not None:
            self.usage.add(self.provider.name)
        start = time.perf_counter()
        try:
            result = self.provider.generate(request, timeout_s=self.timeout_s)
        except RateLimited as error:
            record |= {
                "status": "rate_limited",
                "error": str(error),
                "daily": error.daily,
                "retry_after_s": error.retry_after_s,
            }
        except ProviderError as error:
            record |= {"status": "unavailable", "error": str(error)}
        else:
            record |= {
                "status": "ok",
                "error": None,
                "usage": result.usage,
                "raw": result.raw,
                "sentences": result.sentences,
                "dropped": result.dropped,
                "parsed": result.parsed,
                "image_analyzed": result.image_analyzed,
            }
        record["latency_s"] = round(time.perf_counter() - start, 2)
        save_records(self.out, [record])
        return record

    def call_with_retries(self, case: dict, round_number: int, avoid: list[str]) -> dict | None:
        """The answer record, or None when the call failed. Sets stop_reason to end the run."""
        for attempt in range(RETRIES + 1):
            if self.over_cap():
                self.stop_reason = f"local daily cap {self.daily_cap} reached"
                return None
            record = self.call(case, round_number, avoid)
            if record["status"] == "ok":
                return record
            print(f"  {case['id']} round {round_number}: {record['error']}")
            if record["status"] == "rate_limited":
                if record["daily"]:
                    self.stop_reason = "daily quota of the model reached"
                    return None
                wait = record["retry_after_s"] or 60.0
                if wait > MAX_WAIT_S:
                    self.stop_reason = f"asked to wait {wait:.0f} s"
                    return None
                self.sleep(wait + 1)
            elif attempt < RETRIES:
                self.sleep(5)
        return None

    def run(self, cases: list[dict]) -> dict:
        done = answered(read_records(self.out))
        failed_cases = 0
        for case in cases:
            for case_id, round_number in calls_of(case):
                if (case_id, round_number) in done:
                    continue
                # Like the backend: a new round avoids every sentence shown before.
                earlier = [done.get((case_id, n)) for n in range(1, round_number)]
                if any(record is None for record in earlier):
                    break  # an earlier round failed; later rounds make no sense
                avoid = [s for record in earlier for s in record["sentences"]]
                record = self.call_with_retries(case, round_number, avoid)
                if self.stop_reason:
                    return self.summary(cases, done)
                if record is None:
                    failed_cases += 1
                    if failed_cases >= STOP_AFTER_FAILED_CASES:
                        self.stop_reason = f"{failed_cases} cases failed"
                        return self.summary(cases, done)
                    break
                done[(case_id, round_number)] = record
                shown = " | ".join(record["sentences"]) or "(no suggestions)"
                print(f"  {case_id} round {round_number} {record['latency_s']:.1f} s: {shown}")
        return self.summary(cases, done)

    def summary(self, cases: list[dict], done: dict) -> dict:
        wanted = [call for case in cases for call in calls_of(case)]
        return {
            "wanted": len(wanted),
            "answered": sum(call in done for call in wanted),
            "calls_made": self.calls,
            "stopped": self.stop_reason,
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", required=True, help="provider spec, see src/ai/registry.py")
    parser.add_argument("--set", choices=["core", "full"], default="core")
    parser.add_argument("--cases", nargs="*", help="only these case IDs")
    parser.add_argument("--out", type=Path, default=RUNS)
    parser.add_argument("--rpm", type=float, default=10.0, help="calls per minute at most")
    parser.add_argument(
        "--daily-cap", type=int, default=16, help="stop at this many calls a day (0: no cap)"
    )
    parser.add_argument("--timeout", type=float, default=30.0, help="seconds per call")
    args = parser.parse_args()

    if args.model == "dry:echo":
        provider = DryProvider()
    else:
        try:
            provider = build_provider(args.model)
        except (MissingKey, UnknownSpec) as error:
            print(error)
            return 2
    local = is_local(args.model) or args.model == "dry:echo"
    cap = None if local or args.daily_cap == 0 else args.daily_cap
    runner = Runner(
        provider,
        args.model,
        run_file(args.model, args.out),
        UsageStore(ROOT / "ai_data" / "usage.json"),
        cap,
        pace_s=0.0 if args.model == "dry:echo" else 60.0 / args.rpm,
        timeout_s=180.0 if is_local(args.model) else args.timeout,
    )
    cases = load_cases(args.set, args.cases)
    print(f"{args.model}: {len(cases)} cases, prompt {PROMPT_VERSION}, file {runner.out}")
    result = runner.run(cases)
    print(
        f"Answered {result['answered']} of {result['wanted']} calls "
        f"({result['calls_made']} made now)."
        + (f" Stopped: {result['stopped']}. Run again to continue." if result["stopped"] else "")
    )
    return 0 if result["answered"] == result["wanted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
