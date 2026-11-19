"""Database helpers shared by fixtures and migration tests (test databases only)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

BACKEND_DIR = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_DIR / "alembic.ini"


def run_in_thread[T](fn: Callable[[], T]) -> T:
    """Run blocking code that may call ``asyncio.run`` (Alembic's env.py) off the test loop."""
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(fn).result()


def run_async_in_thread[T](coro_fn: Callable[[], Coroutine[Any, Any, T]]) -> T:
    return run_in_thread(lambda: asyncio.run(coro_fn()))


def alembic_config(url: str) -> Config:
    cfg = Config(str(ALEMBIC_INI))
    cfg.attributes["dburl"] = url
    cfg.attributes["configure_logging"] = False
    return cfg


def assert_test_database(url: str) -> None:
    name = make_url(url).database or ""
    if "test" not in name:
        raise RuntimeError(f"refusing to reset non-test database {name!r}")


def reset_and_migrate(url: str) -> None:
    """Drop the ``app`` schema and migrate to head. Test databases only."""
    assert_test_database(url)

    async def _drop() -> None:
        engine = create_async_engine(url, poolclass=NullPool)
        try:
            async with engine.begin() as conn:
                await conn.execute(text("DROP SCHEMA IF EXISTS app CASCADE"))
        finally:
            await engine.dispose()

    run_async_in_thread(_drop)
    run_in_thread(lambda: command.upgrade(alembic_config(url), "head"))
