"""BUILD_PLAN P1 task 8 / AC1.3: Supabase's anon and authenticated roles can read nothing.

Docker Postgres has no Supabase roles, so the test creates them (NOLOGIN) and grants what
Supabase grants on an exposed schema (USAGE + SELECT). With RLS enabled and no policies, every
``app`` table must return zero rows (or raise a permission error) to those roles, even though a
row exists for every table.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from trail.db.models import USER_OWNED_MODELS, DeletedUser, User

from ..conftest import TestUser
from ..seed import seed_full_account

APP_TABLES = [
    "users",
    *(m.__table__.name for m in USER_OWNED_MODELS),
    "deleted_users",
    "alembic_version",
]


async def _ensure_supabase_roles(session: AsyncSession) -> None:
    await session.execute(
        text(
            """
            DO $$
            BEGIN
              IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                CREATE ROLE anon NOLOGIN;
              END IF;
              IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                CREATE ROLE authenticated NOLOGIN;
              END IF;
            END
            $$;
            """
        )
    )
    await session.execute(text("GRANT USAGE ON SCHEMA app TO anon, authenticated"))
    await session.execute(text("GRANT SELECT ON ALL TABLES IN SCHEMA app TO anon, authenticated"))


def test_rls_test_covers_every_table() -> None:
    assert len(APP_TABLES) == 18
    assert User.__table__.name == "users"


@pytest.mark.parametrize("role", ["anon", "authenticated"])
async def test_supabase_roles_read_nothing(
    db_session: AsyncSession, user_a: TestUser, role: str
) -> None:
    await seed_full_account(db_session, user_a.id)
    db_session.add(DeletedUser(id=uuid.uuid4()))
    await db_session.flush()
    await _ensure_supabase_roles(db_session)

    # Sanity: as the owner (superuser in Docker) every table has a row.
    for table in APP_TABLES:
        owner_count = await db_session.scalar(text(f"SELECT count(*) FROM app.{table}"))
        assert (owner_count or 0) >= 1, f"seed missing for app.{table}"

    results: dict[str, Any] = {}
    for table in APP_TABLES:
        savepoint = await db_session.begin_nested()
        try:
            await db_session.execute(text(f"SET LOCAL ROLE {role}"))
            results[table] = await db_session.scalar(text(f"SELECT count(*) FROM app.{table}"))
        except DBAPIError as exc:
            message = str(exc.orig).lower()
            results[table] = "permission denied" if "permission denied" in message else message
        finally:
            await savepoint.rollback()  # also undoes SET LOCAL ROLE
        current = await db_session.scalar(text("SELECT current_user"))
        assert current != role

    leaked = {t: v for t, v in results.items() if v not in (0, "permission denied")}
    assert leaked == {}, f"rows visible to {role}: {leaked}"
