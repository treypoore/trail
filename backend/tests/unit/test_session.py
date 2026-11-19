"""db/session.py: pooling modes and the lazy, cached engine."""

from __future__ import annotations

from types import SimpleNamespace

from sqlalchemy.pool import NullPool

import trail.db.session as session_mod
from trail.config import Settings
from trail.db.session import NULLPOOL_CONNECT_ARGS, engine_kwargs, get_session_factory


def test_default_pool_settings() -> None:
    kw = engine_kwargs(Settings(_env_file=None, db_nullpool=False))
    assert kw == {"pool_size": 5, "pool_pre_ping": True, "connect_args": {"timeout": 10}}


def test_nullpool_disables_prepared_statement_caches() -> None:
    kw = engine_kwargs(Settings(_env_file=None, db_nullpool=True))
    assert kw["poolclass"] is NullPool
    assert kw["connect_args"] == {
        "timeout": 10,
        "statement_cache_size": 0,
        "prepared_statement_cache_size": 0,
    }
    assert kw["connect_args"] is not NULLPOOL_CONNECT_ARGS  # callers may not mutate the default


def test_no_engine_at_import() -> None:
    assert not any(
        type(v).__name__ in {"AsyncEngine", "Engine"} for v in vars(session_mod).values()
    )


async def test_session_factory_is_lazy_and_cached() -> None:
    settings = Settings(
        _env_file=None, database_url="postgresql+asyncpg://u:p@127.0.0.1:1/never_connected"
    )
    state = SimpleNamespace(settings=settings)
    request = SimpleNamespace(app=SimpleNamespace(state=state))
    assert not hasattr(state, "db_engine")
    first = get_session_factory(request)  # type: ignore[arg-type]
    second = get_session_factory(request)  # type: ignore[arg-type]
    assert first is second
    assert state.db_engine is not None  # created, but never connected
    await session_mod.dispose_engine(state)
    assert state.db_engine is None
