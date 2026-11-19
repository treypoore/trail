"""Async engine and session factory.

Nothing connects at import time. The API builds its engine lazily on first use and keeps it on
``app.state``; tests override :func:`get_session_factory` to hand out a per-test session that is
rolled back afterwards.

With ``DB_NULLPOOL=true`` (prod Lambdas behind the Supabase transaction pooler) the engine uses
``NullPool`` and disables asyncpg's prepared-statement caches, which a transaction pooler breaks
(ARCHITECTURE §6).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from trail.config import Settings

# Anything callable that yields an AsyncSession as an async context manager. An
# ``async_sessionmaker`` satisfies this; tests substitute a factory bound to a rolled-back txn.
SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]

NULLPOOL_CONNECT_ARGS: dict[str, Any] = {
    "statement_cache_size": 0,  # asyncpg's own statement cache
    "prepared_statement_cache_size": 0,  # SQLAlchemy asyncpg dialect cache
}


def engine_kwargs(settings: Settings) -> dict[str, Any]:
    """Engine options for the configured pooling mode (pure; unit-tested)."""
    if settings.db_nullpool:
        return {"poolclass": NullPool, "connect_args": dict(NULLPOOL_CONNECT_ARGS)}
    return {"pool_size": 5, "pool_pre_ping": True}


def create_engine(settings: Settings, url: str | None = None) -> AsyncEngine:
    return create_async_engine(url or settings.database_url, **engine_kwargs(settings))


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


def get_session_factory(request: Request) -> SessionFactory:
    """FastAPI dependency: the app's session factory, created on first use."""
    state = request.app.state
    factory: SessionFactory | None = getattr(state, "session_factory", None)
    if factory is None:
        # No await between the check and the assignment, so this is race-free under asyncio.
        engine = create_engine(state.settings)
        state.db_engine = engine
        factory = create_session_factory(engine)
        state.session_factory = factory
    return factory


async def get_session(
    factory: SessionFactory = Depends(get_session_factory),
) -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request. Services own commit boundaries."""
    async with factory() as session:
        yield session


async def dispose_engine(state: Any) -> None:
    engine: AsyncEngine | None = getattr(state, "db_engine", None)
    if engine is not None:
        await engine.dispose()
        state.db_engine = None
        state.session_factory = None
