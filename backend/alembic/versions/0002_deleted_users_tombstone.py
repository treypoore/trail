"""deleted_users tombstone; RLS on alembic_version

Revision ID: 0002_deleted_users
Revises: 0001_initial
Create Date: 2026-11-19

- ``app.deleted_users``: one row per deleted account (id only, no PII). ``CurrentUser`` refuses
  tombstoned ids so a still-valid access token cannot re-create the account after DELETE /me.
- RLS on ``app.alembic_version`` too, so every relation in ``app`` has it (no policies).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_deleted_users"
down_revision: str | Sequence[str] | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA = "app"


def upgrade() -> None:
    op.create_table(
        "deleted_users",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "deleted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_deleted_users")),
        schema=SCHEMA,
    )
    op.execute("ALTER TABLE app.deleted_users ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE app.alembic_version ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.execute("ALTER TABLE app.alembic_version DISABLE ROW LEVEL SECURITY")
    op.drop_table("deleted_users", schema=SCHEMA)
