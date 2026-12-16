"""Backend provider on top of the prototype fallback chain (src/ai/chain.py).

The chain tries the configured models in order under one deadline. When none of them
answers, the backend gets ProviderUnavailable with a fixed message; the details stay
in `last` for the operator log, which never holds the user's input or photo.
"""

import logging
from pathlib import Path
from time import perf_counter

from app.providers.base import GeneratedSentences, ProviderUnavailable
from app.schemas import SuggestionInput
from src.ai.chain import ATTEMPT_S, DEADLINE_S, AllProvidersFailed, ProviderChain, UsageStore
from src.ai.gemini_common import PROMPT_VERSION
from src.ai.images import jpeg_bytes_to_384
from src.ai.providers import Request
from src.ai.registry import build_entries

# Operator log (REQ-OBS-001): model names, outcomes and timing only. Never the user's
# symbols, intention, scene text, photo or any key.
log = logging.getLogger("app.ai")


class ChainProvider:
    name = "chain"

    def __init__(self, chain: ProviderChain, notes: list[str] | None = None):
        self.chain = chain
        self.notes = notes or []  # specs left out at start, e.g. a key that is not set
        self.last: dict = {}

    @classmethod
    def from_order(
        cls,
        order: str,
        daily_cap: int,
        usage_path: Path | None,
        deadline_s: float = DEADLINE_S,
        attempt_s: float = ATTEMPT_S,
        transport=None,
    ) -> "ChainProvider":
        entries, notes = build_entries(order, daily_cap, transport=transport)
        if not entries:
            raise ValueError("No usable AI provider: check the provider order and the API keys.")
        chain = ProviderChain(
            entries, UsageStore(usage_path), budget_s=deadline_s, attempt_s=attempt_s
        )
        return cls(chain, notes)

    def generate(
        self, payload: SuggestionInput, image: bytes | None, excluded: list[str]
    ) -> GeneratedSentences:
        jpeg = None
        if image:
            try:
                jpeg = jpeg_bytes_to_384(image)
            except Exception:  # noqa: BLE001 - go on with the text; the photo is not analysed
                pass
        request = Request(
            symbols=list(payload.selected_symbols),
            intention=payload.intent_text,
            scene_hint=payload.scene_hint,
            avoid=list(excluded),
            jpeg=jpeg,
        )
        start = perf_counter()
        try:
            outcome = self.chain.generate(request)
        except AllProvidersFailed as error:
            self.remember(None, error.attempts, start, error.deadline_reached)
            raise ProviderUnavailable("No AI provider is available.") from None
        self.remember(outcome.result.provider, outcome.attempts, start, False)
        # An answer that was not JSON is already an empty list here: "no suggestions".
        return GeneratedSentences(
            outcome.result.sentences,
            outcome.result.image_analyzed,
            model=outcome.result.provider,
            prompt_version=PROMPT_VERSION,
        )

    def remember(self, provider, attempts, start: float, deadline_reached: bool) -> None:
        # One assignment of a new dict, so parallel requests never see a half-written one.
        last = {
            "provider": provider,
            "attempts": [{"provider": a.provider, "outcome": a.outcome} for a in attempts],
            "latency_ms": int((perf_counter() - start) * 1000),
            "deadline_reached": deadline_reached,
        }
        self.last = last
        steps = "; ".join(f"{a['provider']}: {a['outcome']}" for a in last["attempts"])
        if provider:
            log.info("AI answer from %s in %d ms [%s]", provider, last["latency_ms"], steps)
        else:
            log.warning(
                "AI unavailable after %d ms, deadline reached: %s [%s]",
                last["latency_ms"],
                deadline_reached,
                steps,
            )
