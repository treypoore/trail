"""AC1.1: the migration chain builds exactly what the models declare, and round-trips."""

from __future__ import annotations

from typing import Any

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from trail.db import models  # noqa: F401  (registers tables)
from trail.db.alembic_filters import migration_context_opts
from trail.db.base import Base

from ..db_utils import alembic_config, run_in_thread

EXPECTED_TABLES = {
    "deleted_users",
    "users",
    "goals",
    "sources",
    "chunks",
    "concepts",
    "concept_mentions",
    "concept_edges",
    "cards",
    "reviews",
    "tutor_threads",
    "tutor_messages",
    "weekly_reports",
    "jobs",
    "llm_calls",
    "corrections",
    "usage_daily",
}
EXPECTED_ENUMS = {
    "source_kind",
    "source_status",
    "concept_status",
    "relation_type",
    "edge_origin",
    "card_type",
    "card_status",
    "job_status",
}
NAMED_INDEXES = {
    "goals_one_active",
    "sources_dedupe",
    "chunks_embedding_hnsw",
    "chunks_tsv_gin",
    "concepts_unique_active",
    "concepts_embedding_hnsw",
    "cards_due",
    "jobs_poll",
    # 0003: FK indexes for source-delete cascades
    "ix_cards_source_id",
    "ix_cards_chunk_id",
    "ix_concept_mentions_chunk_id",
    "ix_concepts_definition_chunk_id",
    # 0004: review idempotency
    "reviews_idempotency",
}


def _diff(sync_conn: Connection) -> list[Any]:
    opts = migration_context_opts()
    opts.pop("version_table_schema")
    ctx = MigrationContext.configure(sync_conn, opts=opts)
    return list(compare_metadata(ctx, Base.metadata))


async def test_models_match_migrations(db_session: AsyncSession) -> None:
    conn = await db_session.connection()
    diff = await conn.run_sync(_diff)
    assert diff == [], f"models and migrations disagree; autogenerate would emit: {diff}"


async def test_model_diff_check_is_sensitive(db_session: AsyncSession) -> None:
    # Guard against a vacuous comparison: a missing index must show up (rolled back after).
    await db_session.execute(text("DROP INDEX app.ix_chunks_user_id"))
    conn = await db_session.connection()
    diff = await conn.run_sync(_diff)
    assert any("ix_chunks_user_id" in repr(d) for d in diff)


async def test_schema_objects_exist(db_session: AsyncSession) -> None:
    tables = set(
        (
            await db_session.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'app'")
            )
        ).scalars()
    )
    assert tables == EXPECTED_TABLES | {"alembic_version"}

    enums = set(
        (
            await db_session.execute(
                text(
                    "SELECT t.typname FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace"
                    " WHERE n.nspname = 'app' AND t.typtype = 'e'"
                )
            )
        ).scalars()
    )
    assert enums == EXPECTED_ENUMS

    indexes = {
        row.indexname: row.indexdef
        for row in await db_session.execute(
            text("SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'app'")
        )
    }
    assert set(indexes) >= NAMED_INDEXES
    assert "hnsw" in indexes["chunks_embedding_hnsw"]
    assert "vector_cosine_ops" in indexes["chunks_embedding_hnsw"]
    assert "gin" in indexes["chunks_tsv_gin"]
    assert "WHERE is_active" in indexes["goals_one_active"]
    assert "WHERE (content_hash IS NOT NULL)" in indexes["sources_dedupe"]
    assert "WHERE (status = 'active'" in indexes["concepts_unique_active"]


async def test_rls_enabled_on_every_app_relation(db_session: AsyncSession) -> None:
    # Every ordinary table in `app`, alembic_version included, must have RLS (and no policies).
    rows = await db_session.execute(
        text(
            "SELECT c.relname, c.relrowsecurity FROM pg_class c"
            " JOIN pg_namespace n ON n.oid = c.relnamespace"
            " WHERE n.nspname = 'app' AND c.relkind = 'r'"
        )
    )
    flags = {r.relname: r.relrowsecurity for r in rows}
    assert set(flags) == EXPECTED_TABLES | {"alembic_version"}
    assert all(flags.values()), f"RLS disabled on: {[t for t, on in flags.items() if not on]}"
    policies = await db_session.scalar(
        text("SELECT count(*) FROM pg_policies WHERE schemaname = 'app'")
    )
    assert policies == 0


async def test_tsv_is_generated_from_text(db_session: AsyncSession) -> None:
    value = await db_session.scalar(
        text(
            "SELECT generation_expression FROM information_schema.columns"
            " WHERE table_schema = 'app' AND table_name = 'chunks' AND column_name = 'tsv'"
        )
    )
    assert value is not None
    assert "to_tsvector" in value


async def test_downgrade_base_then_upgrade_head(migrated_db: str, db_engine: AsyncEngine) -> None:
    cfg = alembic_config(migrated_db)
    run_in_thread(lambda: command.downgrade(cfg, "base"))
    async with db_engine.connect() as conn:
        left = set(
            (
                await conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'app'"))
            ).scalars()
        )
        enums_left = await conn.scalar(
            text(
                "SELECT count(*) FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace"
                " WHERE n.nspname = 'app' AND t.typtype = 'e'"
            )
        )
        vector_ext = await conn.scalar(
            text("SELECT count(*) FROM pg_extension WHERE extname = 'vector'")
        )
    assert left <= {"alembic_version"}, f"downgrade left tables behind: {left}"
    assert enums_left == 0
    assert vector_ext == 1, "downgrade must not drop the shared vector extension"

    run_in_thread(lambda: command.upgrade(cfg, "head"))
    async with db_engine.connect() as conn:
        tables = set(
            (
                await conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'app'"))
            ).scalars()
        )
        version = await conn.scalar(text("SELECT version_num FROM app.alembic_version"))
    assert tables == EXPECTED_TABLES | {"alembic_version"}
    assert version == "0004_review_idempotency"
