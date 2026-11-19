"""migrate Lambda: path resolution, URL precedence, idempotent re-run (local Docker DB only)."""

from __future__ import annotations

from pathlib import Path

import pytest

import trail.migrate_handler as mh
from trail.config import Settings


def test_alembic_ini_resolves_without_depending_on_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    ini = mh.find_alembic_ini()
    assert ini.name == "alembic.ini"
    assert (ini.parent / "alembic" / "env.py").is_file()


def test_migrate_url_falls_back_to_database_url() -> None:
    plain = Settings(_env_file=None, database_url="postgresql+asyncpg://a@h/db")
    assert plain.migrate_database_url == "postgresql+asyncpg://a@h/db"
    direct = plain.model_copy(update={"database_url_migrate": "postgresql+asyncpg://a@h:5432/db"})
    assert direct.migrate_database_url.endswith(":5432/db")


def test_build_config_uses_the_given_url_and_keeps_structlog() -> None:
    cfg = mh.build_config("postgresql+asyncpg://x@y/z")
    assert cfg.attributes["dburl"] == "postgresql+asyncpg://x@y/z"
    assert cfg.attributes["configure_logging"] is False


def test_rerun_at_head_is_a_noop_and_returns_status(migrated_db: str, settings: Settings) -> None:
    s = settings.model_copy(update={"database_url": "postgresql+asyncpg://nope@nowhere/x"})
    s = s.model_copy(update={"database_url_migrate": migrated_db})
    first = mh.run_migrations(s)
    second = mh.run_migrations(s)
    assert first == second
    assert first["status"] == "ok"
    assert first["head"] == "0005_tutor_partial"


def test_failure_raises_without_leaking_the_connection_string(settings: Settings) -> None:
    bad = settings.model_copy(
        update={"database_url_migrate": "postgresql+asyncpg://trail:hunter2@127.0.0.1:1/trail_test"}
    )
    with pytest.raises(mh.MigrationError) as info:
        mh.run_migrations(bad)
    assert "hunter2" not in str(info.value)
