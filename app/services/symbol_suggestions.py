from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.models import Feedback, GenerationRequest
from app.symbol_suggestion_schemas import (
    SuggestedSymbol,
    SymbolSuggestionInput,
    SymbolSuggestionOutput,
)

MAX_SYMBOLS = 4
HISTORY_LIMIT = 200


def order_symbols(candidates: list[str], accepted_rows: list) -> list[SuggestedSymbol]:
    """Pick the symbols to show; accepted_rows holds selected_symbols, newest first."""
    counts = Counter()
    for chosen in accepted_rows:
        # The column is free JSON: in a legacy string, "in" would match substrings.
        if isinstance(chosen, list):
            counts.update(symbol for symbol in candidates if symbol in chosen)

    # Equal counts keep the order they were first seen in: newest row, then request order.
    accepted = [symbol for symbol, _ in counts.most_common()]
    fresh = [symbol for symbol in candidates if symbol not in counts]
    # One place stays open, or the same symbols would come back every time.
    kept = accepted[: MAX_SYMBOLS - 1] if fresh else accepted[:MAX_SYMBOLS]
    result = kept + fresh[: MAX_SYMBOLS - len(kept)]
    return [SuggestedSymbol(symbol=symbol, accepted_before=symbol in counts) for symbol in result]


def rank_symbols(
    payload: SymbolSuggestionInput, sessions: sessionmaker, *, user_id: str
) -> SymbolSuggestionOutput:
    """Read the user's accepted requests without calling a provider or writing records."""
    # Photo requests count too: the user still chose the symbols.
    statement = (
        select(GenerationRequest.selected_symbols)
        .join(Feedback, Feedback.request_id == GenerationRequest.id)
        .where(Feedback.action == "accepted", GenerationRequest.user_id == user_id)
        .order_by(Feedback.updated_at.desc(), GenerationRequest.id.asc())
        .limit(HISTORY_LIMIT)
    )
    with sessions() as db:
        accepted_rows = db.scalars(statement).all()
    return SymbolSuggestionOutput(symbols=order_symbols(payload.symbols, accepted_rows))
