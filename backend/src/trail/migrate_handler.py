"""Migrate Lambda: ``trail.migrate_handler.handler`` (DEPLOY §5.5).

Runs ``alembic upgrade head`` on every deploy (a CDK Trigger, before the API and worker are
updated), so new code never meets an old schema. Safe to re-run: upgrading a database that is
already at head is a no-op. A failure raises, which fails the deploy.

``alembic.ini`` and ``alembic/`` are located relative to this file (the bundle root in Lambda,
``backend/`` in a checkout), never the working directory. The DB URL is ``DATABASE_URL_MIGRATE``
when set (a direct or session-mode connection is the safe choice for DDL such as ``CREATE
EXTENSION``), otherwise ``DATABASE_URL``. ``alembic/env.py`` uses NullPool and no statement
caches, so the transaction pooler works too.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

from trail.config import Settings, get_settings
from trail.logging import configure_logging, get_logger

log = get_logger("trail.migrate")


class MigrationError(RuntimeError):
    """Migration failed. The message carries the exception class only (no DSN, no SQL values)."""


def find_alembic_ini() -> Path:
    here = Path(__file__).resolve()
    for root in (here.parents[1], here.parents[2]):  # bundle root; backend/ (src layout)
        candidate = root / "alembic.ini"
        if candidate.is_file():
            return candidate
    raise MigrationError("alembic.ini not found next to the trail package")


def build_config(url: str) -> Config:
    cfg = Config(str(find_alembic_ini()))
    cfg.attributes["dburl"] = url
    cfg.attributes["configure_logging"] = False  # keep structlog's JSON logging
    return cfg


def run_migrations(settings: Settings) -> dict[str, Any]:
    cfg = build_config(settings.migrate_database_url)
    head = ScriptDirectory.from_config(cfg).get_current_head()
    try:
        command.upgrade(cfg, "head")
    except Exception as exc:
        log.error("migration_failed", error=type(exc).__name__)
        raise MigrationError(f"alembic upgrade failed: {type(exc).__name__}") from None
    log.info("migration_ok", head=head)
    return {"status": "ok", "head": head}


def handler(event: Any, context: Any) -> dict[str, Any]:
    settings = get_settings()
    configure_logging(settings.log_level)
    return run_migrations(settings)
