"""pgvector works whether the extension lives in ``public`` (Docker) or ``extensions`` (Supabase).

The ``db_session`` fixture installs the same search_path hook as the app's engine, so running the
whole suite with TEST_DATABASE_URL pointing at a database created with
``CREATE EXTENSION vector WITH SCHEMA extensions`` exercises the Supabase layout (done by hand
for Phase 6; see PROGRESS). These tests assert the hook itself.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from trail.config import Settings
from trail.db.session import VECTOR_SEARCH_PATH, create_engine, install_search_path


def test_search_path_covers_both_layouts_and_not_app() -> None:
    parts = [p.strip() for p in VECTOR_SEARCH_PATH.split(",")]
    assert "public" in parts
    assert "extensions" in parts
    assert "app" not in parts  # keeps alembic's drift check relative to nothing


async def test_vector_operator_resolves_in_a_session(db_session: AsyncSession) -> None:
    value = await db_session.scalar(text("SELECT '[1,2,3]'::vector <=> '[1,2,3]'::vector"))
    assert value == pytest.approx(0.0)
    path = await db_session.scalar(text("SHOW search_path"))
    assert path == VECTOR_SEARCH_PATH


async def test_search_path_is_transaction_local(migrated_db: str) -> None:
    """SET LOCAL: nothing leaks to the next transaction on the connection (pooler-safe)."""
    engine = install_search_path(create_async_engine(migrated_db))
    try:
        async with engine.connect() as conn:
            async with conn.begin():
                assert await conn.scalar(text("SHOW search_path")) == VECTOR_SEARCH_PATH
                await conn.execute(text("SET LOCAL search_path TO pg_catalog"))
            async with conn.begin():
                assert await conn.scalar(text("SHOW search_path")) == VECTOR_SEARCH_PATH
    finally:
        await engine.dispose()


async def test_create_engine_installs_the_hook(settings: Settings, migrated_db: str) -> None:
    engine = create_engine(settings.model_copy(update={"db_nullpool": True}), migrated_db)
    try:
        async with engine.connect() as conn:
            assert await conn.scalar(text("SHOW search_path")) == VECTOR_SEARCH_PATH
    finally:
        await engine.dispose()


async def test_plain_engine_has_no_hook(migrated_db: str) -> None:
    engine = create_async_engine(migrated_db, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            assert await conn.scalar(text("SHOW search_path")) != VECTOR_SEARCH_PATH
    finally:
        await engine.dispose()
