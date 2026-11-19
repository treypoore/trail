"""FastAPI app factory."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from trail.api.routes import health
from trail.config import Settings, get_settings
from trail.errors import register_exception_handlers
from trail.logging import configure_logging, get_logger
from trail.middleware import REQUEST_ID_HEADER, RequestIdMiddleware


class UnsafeConfigError(RuntimeError):
    """Raised at startup when the configuration is unsafe to run."""


def _assert_safe_config(settings: Settings) -> None:
    # Settings validation already enforces this; re-check here so a hand-built Settings
    # (e.g. model_construct) can never start the app with test auth outside ENV=test.
    if settings.auth_test_mode and settings.env != "test":
        raise UnsafeConfigError("AUTH_TEST_MODE=true is only allowed when ENV=test")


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
    )
    app.state.settings = settings

    register_exception_handlers(app)

    # Middleware order: the last added is outermost. RequestId wraps CORS so every response,
    # including CORS preflights, carries X-Request-ID.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER],
    )
    app.add_middleware(RequestIdMiddleware)

    app.include_router(health.router)

    get_logger("trail.startup").info("app_created", env=settings.env)
    return app


app = create_app()
