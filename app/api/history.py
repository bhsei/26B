from dataclasses import asdict

from fastapi import APIRouter, Depends
from sqlalchemy.orm import sessionmaker

from app.services.history import clear_user_history


def create_history_router(sessions: sessionmaker, authenticated_write) -> APIRouter:
    router = APIRouter(tags=["history"])

    @router.delete("/api/history")
    def clear_history(user=Depends(authenticated_write)) -> dict[str, int]:
        return asdict(clear_user_history(sessions, user_id=user.user_id))

    return router
