from collections import Counter
from datetime import timedelta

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
# An accepted request counts half as much every 30 days, so habits can change. The value
# is an estimate; no user data supports it yet.
HALF_LIFE = timedelta(days=30)


def order_symbols(candidates: list[str], accepted_rows: list) -> list[SuggestedSymbol]:
    """Pick the symbols to show.

    accepted_rows holds (selected_symbols, accepted_at), newest first.
    """
    scores = Counter()
    for chosen, accepted_at in accepted_rows:
        # Age is measured from the newest row, not from today: the order is the same and
        # the result does not depend on the clock.
        weight = 0.5 ** ((accepted_rows[0][1] - accepted_at) / HALF_LIFE)
        # The column is free JSON: in a legacy string, "in" would match substrings.
        if isinstance(chosen, list):
            for symbol in candidates:
                if symbol in chosen:
                    scores[symbol] += weight

    # Equal scores keep the order they were first seen in: newest row, then request order.
    accepted = [symbol for symbol, _ in scores.most_common()]
    fresh = [symbol for symbol in candidates if symbol not in scores]
    # One place stays open, or the same symbols would come back every time.
    kept = accepted[: MAX_SYMBOLS - 1] if fresh else accepted[:MAX_SYMBOLS]
    result = kept + fresh[: MAX_SYMBOLS - len(kept)]
    return [SuggestedSymbol(symbol=symbol, accepted_before=symbol in scores) for symbol in result]


def rank_symbols(
    payload: SymbolSuggestionInput, sessions: sessionmaker, *, user_id: str
) -> SymbolSuggestionOutput:
    """Read the user's accepted requests without calling a provider or writing records."""
    # Photo requests count too: the user still chose the symbols.
    statement = (
        select(GenerationRequest.selected_symbols, Feedback.updated_at)
        .join(Feedback, Feedback.request_id == GenerationRequest.id)
        .where(Feedback.action == "accepted", GenerationRequest.user_id == user_id)
        .order_by(Feedback.updated_at.desc(), GenerationRequest.id.asc())
        .limit(HISTORY_LIMIT)
    )
    with sessions() as db:
        accepted_rows = db.execute(statement).all()
    return SymbolSuggestionOutput(symbols=order_symbols(payload.symbols, accepted_rows))
