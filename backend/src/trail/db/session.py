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
from sqlalchemy import event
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

# Fail a dead database in seconds (asyncpg's default is 60 s, which would outlive a Lambda).
CONNECT_TIMEOUT_SECONDS = 10

NULLPOOL_CONNECT_ARGS: dict[str, Any] = {
    "timeout": CONNECT_TIMEOUT_SECONDS,
    "statement_cache_size": 0,  # asyncpg's own statement cache
    "prepared_statement_cache_size": 0,  # SQLAlchemy asyncpg dialect cache
}


# pgvector's type and operators live in ``public`` locally and in ``extensions`` on Supabase.
# Tables and enums are always schema-qualified (``app.*``), so ``app`` stays off the path (the
# migration drift check reflects relative to it); the path only has to find ``vector``.
VECTOR_SEARCH_PATH = "public, extensions"


def install_search_path(engine: AsyncEngine) -> AsyncEngine:
    """Run ``SET LOCAL search_path`` at the start of every transaction on ``engine``.

    Why not ``connect_args={"server_settings": ...}``: a startup parameter is rejected by some
    poolers, and a connect-time ``SET`` leaks across clients in transaction-pooling mode. ``SET
    LOCAL`` lives and dies with the transaction, so it is correct through any pooler, and it
    works the same for the ``public`` (Docker) and ``extensions`` (Supabase) layouts.
    """

    @event.listens_for(engine.sync_engine, "begin")
    def _set_search_path(conn: Any) -> None:
        conn.exec_driver_sql(f"SET LOCAL search_path TO {VECTOR_SEARCH_PATH}")

    return engine


def engine_kwargs(settings: Settings) -> dict[str, Any]:
    """Engine options for the configured pooling mode (pure; unit-tested)."""
    if settings.db_nullpool:
        return {"poolclass": NullPool, "connect_args": dict(NULLPOOL_CONNECT_ARGS)}
    return {
        "pool_size": 5,
        "pool_pre_ping": True,
        "connect_args": {"timeout": CONNECT_TIMEOUT_SECONDS},
    }


def create_engine(settings: Settings, url: str | None = None) -> AsyncEngine:
    engine = create_async_engine(url or settings.database_url, **engine_kwargs(settings))
    return install_search_path(engine)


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
