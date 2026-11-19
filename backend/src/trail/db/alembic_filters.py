"""Autogenerate scope: only objects in the ``app`` schema, never the version table.

Shared by ``alembic/env.py`` and the models-vs-migrations test so both compare the same thing.
"""

from __future__ import annotations

from typing import Any

from trail.db.base import APP_SCHEMA

VERSION_TABLE = "alembic_version"


def include_name(name: str | None, type_: str, parent_names: Any) -> bool:
    if type_ == "schema":
        return name == APP_SCHEMA
    if type_ == "table":
        return name != VERSION_TABLE
    return True


def include_object(
    obj: Any, name: str | None, type_: str, reflected: bool, compare_to: Any
) -> bool:
    if type_ == "table":
        return getattr(obj, "schema", None) == APP_SCHEMA and name != VERSION_TABLE
    return True


def migration_context_opts() -> dict[str, Any]:
    return {
        "include_schemas": True,
        "include_name": include_name,
        "include_object": include_object,
        "version_table_schema": APP_SCHEMA,
        "compare_type": True,
    }
