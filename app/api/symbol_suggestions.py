from fastapi import APIRouter, Depends
from sqlalchemy.orm import sessionmaker

from app.services.symbol_suggestions import rank_symbols
from app.symbol_suggestion_schemas import SymbolSuggestionInput, SymbolSuggestionOutput


def create_symbol_suggestions_router(sessions: sessionmaker, authenticated_write) -> APIRouter:
    router = APIRouter()

    @router.post(
        "/api/suggestions/symbols",
        response_model=SymbolSuggestionOutput,
        status_code=200,
        summary="Order the symbols of a place by the user's accepted requests",
        description=(
            "Read-only lookup. Returns up to four of the submitted symbols: those in "
            "the user's accepted requests first, with one place kept for a symbol not "
            "accepted yet. Does not call the generation provider or create a new "
            "interaction."
        ),
    )
    def suggested_symbols(payload: SymbolSuggestionInput, user=Depends(authenticated_write)):
        return rank_symbols(payload, sessions, user_id=user.user_id)

    return router
