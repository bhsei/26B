import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.api.auth import create_auth_router
from app.api.feedback import create_feedback_router
from app.api.health import create_health_router
from app.api.history import create_history_router
from app.api.lexicon import create_lexicon_router
from app.api.reuse import create_reuse_router
from app.api.suggestions import create_suggestions_router
from app.api.symbol_suggestions import create_symbol_suggestions_router
from app.auth import make_auth_dependencies
from app.config import Settings
from app.database import make_database
from app.errors import AppError, register_error_handlers
from app.logging_privacy import install_access_log_privacy
from app.providers.base import SentenceProvider
from app.providers.chain import ChainProvider
from app.providers.mock import MockProvider
from src.ai.chain import DEFAULT_ORDER

STATIC = Path(__file__).parent / "static"
log = logging.getLogger("app.ai")


def make_provider(settings: Settings) -> SentenceProvider:
    """The provider named by AI_PROVIDER. A chain without any usable model stops the
    start with a clear error instead of answering 503 to every user."""
    if settings.ai_provider != "chain":
        return MockProvider()
    provider = ChainProvider.from_order(
        settings.ai_provider_order or DEFAULT_ORDER,
        settings.ai_daily_cap,
        Path(settings.ai_usage_file),
    )
    for note in provider.notes:
        log.warning("AI provider left out: %s", note)
    return provider


def create_app(settings: Settings | None = None, provider: SentenceProvider | None = None):
    install_access_log_privacy()
    settings = settings or Settings()
    provider = provider or make_provider(settings)
    engine, sessions = make_database(settings.database_url)

    @asynccontextmanager
    async def lifespan(app):
        yield
        engine.dispose()

    app = FastAPI(title="The Outliers AAC API", version="0.1.0", lifespan=lifespan)
    register_error_handlers(app)
    app.state.engine = engine
    app.state.provider = provider
    app.state.sessions = sessions
    current_user, authenticated_write = make_auth_dependencies(sessions, settings)
    app.include_router(create_auth_router(sessions, settings, current_user, authenticated_write))

    @app.middleware("http")
    async def private_responses(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/") or request.url.path == "/app":
            response.headers["Cache-Control"] = "no-store"
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token", "X-Requested-With"],
    )
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/", include_in_schema=False)
    def login_page():
        return FileResponse(STATIC / "login.html")

    @app.get("/app", include_in_schema=False)
    def demo(request: Request):
        try:
            current_user(request)
        except AppError as exc:
            if exc.status_code == 401:
                return RedirectResponse("/", status_code=303)
            raise
        return FileResponse(STATIC / "index.html")

    app.include_router(create_health_router(sessions, provider))
    app.include_router(create_suggestions_router(settings, sessions, provider, authenticated_write))
    app.include_router(create_feedback_router(sessions, authenticated_write))
    app.include_router(create_history_router(sessions, authenticated_write))
    app.include_router(create_reuse_router(sessions, authenticated_write))
    app.include_router(create_symbol_suggestions_router(sessions, authenticated_write))
    app.include_router(create_lexicon_router(sessions))

    return app


app = create_app()
