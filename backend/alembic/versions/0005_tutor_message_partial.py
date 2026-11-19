"""tutor_messages.partial: persist the "some of this isn't cited" flag (AI_SPEC §7.3)

Revision ID: 0005_tutor_partial
Revises: 0004_review_idempotency
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_tutor_partial"
down_revision: str | Sequence[str] | None = "0004_review_idempotency"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "app"


def upgrade() -> None:
    op.add_column(
        "tutor_messages", sa.Column("partial", sa.Boolean(), nullable=True), schema=SCHEMA
    )


def downgrade() -> None:
    op.drop_column("tutor_messages", "partial", schema=SCHEMA)
