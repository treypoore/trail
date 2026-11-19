"""Review idempotency key

Revision ID: 0004_review_idempotency
Revises: 0003_fk_indexes
Create Date: 2026-11-19

``POST /review/{card_id}`` takes an ``Idempotency-Key`` header; a repeated key must create one
review row (AC4.4). The partial unique index makes that a database guarantee.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_review_idempotency"
down_revision: str | Sequence[str] | None = "0003_fk_indexes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "app"


def upgrade() -> None:
    op.add_column("reviews", sa.Column("idempotency_key", sa.Text(), nullable=True), schema=SCHEMA)
    op.create_index(
        "reviews_idempotency",
        "reviews",
        ["user_id", "idempotency_key"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("reviews_idempotency", table_name="reviews", schema=SCHEMA)
    op.drop_column("reviews", "idempotency_key", schema=SCHEMA)
