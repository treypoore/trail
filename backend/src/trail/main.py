"""FastAPI app factory.

There is deliberately no module-level ``app``: importing this module must not read settings or
the repo-root .env. Run with ``uvicorn --factory trail.main:create_app``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from trail.api.routes import cards, concepts, health, me, review, sources, tutor
from trail.config import Settings, get_settings
from trail.db.session import dispose_engine
from trail.errors import register_exception_handlers
from trail.logging import configure_logging, get_logger
from trail.middleware import (
    REQUEST_ID_HEADER,
    RequestIdMiddleware,
    SecurityHeadersMiddleware,
    UnhandledErrorMiddleware,
)

API_V1_PREFIX = "/api/v1"


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    # The engine is created lazily on first DB use (db.session.get_session_factory).
    yield
    await dispose_engine(app.state)


class UnsafeConfigError(RuntimeError):
    """Raised at startup when the configuration is unsafe to run."""


def _assert_safe_config(settings: Settings) -> None:
    # Settings validation already enforces this; re-check here so a hand-built Settings
    # (e.g. model_construct) can never start the app with test auth outside ENV=test.
    if settings.auth_test_mode and settings.env != "test":
        raise UnsafeConfigError("AUTH_TEST_MODE=true is only allowed when ENV=test")
    if settings.aws_lambda_function_name and (settings.auth_test_mode or settings.env != "prod"):
        raise UnsafeConfigError("inside AWS Lambda ENV must be 'prod' and AUTH_TEST_MODE off")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    _assert_safe_config(settings)
    configure_logging(settings.log_level)

    is_prod = settings.env == "prod"
    app = FastAPI(
        title="Trail API",
        version="0.1.0",
        docs_url=None if is_prod else "/docs",
        redoc_url=None,
        openapi_url=None if is_prod else "/openapi.json",
        lifespan=_lifespan,
    )
    app.state.settings = settings

    register_exception_handlers(app)

    # Middleware: the last added is outermost, so requests flow
    # RequestId -> SecurityHeaders -> CORS -> UnhandledError -> app. RequestId outermost means
    # every response (preflights and 500s included) carries X-Request-ID; UnhandledError inside
    # CORS means a 500 still carries CORS headers. CORS per SECURITY §5: explicit origins, no
    # credentials (the Bearer token is a header, not a cookie).
    app.add_middleware(UnhandledErrorMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER],
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestIdMiddleware)

    app.include_router(health.router)
    app.include_router(me.router, prefix=API_V1_PREFIX)
    app.include_router(sources.router, prefix=API_V1_PREFIX)
    app.include_router(concepts.router, prefix=API_V1_PREFIX)
    app.include_router(review.router, prefix=API_V1_PREFIX)
    app.include_router(cards.router, prefix=API_V1_PREFIX)
    app.include_router(tutor.router, prefix=API_V1_PREFIX)

    get_logger("trail.startup").info("app_created", env=settings.env)
    return app
