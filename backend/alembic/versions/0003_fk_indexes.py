"""FK indexes for source deletion cascades

Revision ID: 0003_fk_indexes
Revises: 0002_deleted_users
Create Date: 2026-11-19

Phase 2 adds DELETE /sources/{id}, which cascades to chunks, mentions and cards and sets
``concepts.definition_chunk_id`` / ``cards.chunk_id`` to NULL. Without these indexes each cascade
is a sequential scan (Phase 1 review, "missing FK indexes").
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0003_fk_indexes"
down_revision: str | Sequence[str] | None = "0002_deleted_users"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "app"

INDEXES: tuple[tuple[str, str, str], ...] = (
    ("ix_cards_source_id", "cards", "source_id"),
    ("ix_cards_chunk_id", "cards", "chunk_id"),
    ("ix_concept_mentions_chunk_id", "concept_mentions", "chunk_id"),
    ("ix_concepts_definition_chunk_id", "concepts", "definition_chunk_id"),
)


def upgrade() -> None:
    for name, table, column in INDEXES:
        op.create_index(name, table, [column], unique=False, schema=SCHEMA)


def downgrade() -> None:
    for name, table, _column in reversed(INDEXES):
        op.drop_index(name, table_name=table, schema=SCHEMA)
