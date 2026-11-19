"""``app.users`` plus the account-wide operations (export, delete) that span every table."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert

from trail.db.models import USER_OWNED_MODELS, DeletedUser, LlmCall, User
from trail.db.repositories.base import UserScopedRepository

# Derived/bulky columns left out of exports: embeddings and the generated full-text vector.
EXPORT_EXCLUDED_COLUMNS: frozenset[str] = frozenset({"embedding", "tsv"})
# Per-table exclusions: chunk text is reconstructible from sources.raw_text plus the offsets.
EXPORT_EXCLUDED_BY_TABLE: dict[str, frozenset[str]] = {"chunks": frozenset({"text"})}
EXPORT_BATCH_SIZE = 500

SETTINGS_FIELDS: frozenset[str] = frozenset(
    {"timezone", "daily_new_card_limit", "desired_retention"}
)


class UserRepository(UserScopedRepository):
    async def get(self, user_id: uuid.UUID) -> User | None:
        stmt = select(User).where(User.id == user_id).execution_options(populate_existing=True)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def upsert(self, user_id: uuid.UUID, email: str) -> None:
        """Create the row on first sight; concurrent first requests are safe (DO NOTHING)."""
        stmt = (
            insert(User)
            .values(id=user_id, email=email)
            .on_conflict_do_nothing(index_elements=[User.id])
        )
        await self.session.execute(stmt)

    async def update_settings(self, user_id: uuid.UUID, values: dict[str, Any]) -> User | None:
        unknown = set(values) - SETTINGS_FIELDS
        if unknown:
            raise ValueError(f"not a settings field: {sorted(unknown)}")
        if not values:
            return await self.get(user_id)
        result = await self.session.execute(update(User).where(User.id == user_id).values(**values))
        if getattr(result, "rowcount", 0) == 0:
            return None
        return await self.get(user_id)

    async def is_tombstoned(self, user_id: uuid.UUID) -> bool:
        stmt = select(DeletedUser.id).where(DeletedUser.id == user_id)
        return (await self.session.execute(stmt)).first() is not None

    async def delete(self, user_id: uuid.UUID) -> None:
        """Hard-delete the user and all their data, and record a tombstone (same transaction).

        ``app.llm_calls`` has no FK (ARCHITECTURE §4) so it is deleted explicitly; every other
        user-owned table cascades from ``app.users``. Idempotent: a repeat call is a no-op.
        """
        await self.session.execute(delete(LlmCall).where(LlmCall.user_id == user_id))
        await self.session.execute(delete(User).where(User.id == user_id))
        await self.session.execute(
            insert(DeletedUser)
            .values(id=user_id)
            .on_conflict_do_nothing(index_elements=[DeletedUser.id])
        )

    async def export(self, user_id: uuid.UUID, section: str) -> AsyncIterator[dict[str, Any]]:
        """Stream one export section's rows for ``user_id`` as plain dicts.

        ``section`` is ``"user"`` (the profile row) or a user-owned table name (see
        :func:`export_sections`). Embeddings and ``tsv`` are omitted.
        """
        table, owner_col = _EXPORT_TABLES[section]
        excluded = EXPORT_EXCLUDED_COLUMNS | EXPORT_EXCLUDED_BY_TABLE.get(section, frozenset())
        cols = [c for c in table.c if c.name not in excluded]
        stmt = (
            select(*cols)
            .where(owner_col == user_id)
            .order_by(*table.primary_key.columns)
            .execution_options(yield_per=EXPORT_BATCH_SIZE)
        )
        result = await self.session.stream(stmt)
        async for row in result.mappings():
            yield dict(row)


def _export_tables() -> dict[str, tuple[Any, Any]]:
    user_table: Any = User.__table__
    tables: dict[str, tuple[Any, Any]] = {"user": (user_table, user_table.c.id)}
    for model in USER_OWNED_MODELS:
        table: Any = model.__table__
        tables[table.name] = (table, table.c.user_id)
    return tables


_EXPORT_TABLES = _export_tables()


def export_sections() -> list[str]:
    """Every export section, in order: the profile, then each user-owned table."""
    return list(_EXPORT_TABLES)
