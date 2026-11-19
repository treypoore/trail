"""backend/scripts/e2e_api.py: ENV=test only, test database only, never the .env DATABASE_URL."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "e2e_api.py"
TEST_URL = "postgresql+asyncpg://trail:trail@localhost:54329/trail_test"


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("e2e_api", SCRIPT)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("env", [None, "local", "prod"])
def test_refuses_outside_test_env(env: str | None) -> None:
    script = _load_script()
    environ = {"TEST_DATABASE_URL": TEST_URL} | ({"ENV": env} if env else {})
    with pytest.raises(script.UnsafeE2EConfigError, match="ENV=test"):
        script.build_settings(environ)


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+asyncpg://trail:trail@localhost:54329/trail",
        "postgresql+asyncpg://u:p@db.example.supabase.co:5432/postgres",
    ],
)
def test_refuses_non_test_database(url: str) -> None:
    script = _load_script()
    with pytest.raises(script.UnsafeE2EConfigError, match="non-test database"):
        script.build_settings({"ENV": "test", "TEST_DATABASE_URL": url})


def test_uses_test_database_and_test_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    # A dev DATABASE_URL in the process env must not leak into the e2e API.
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://trail:trail@localhost:54329/trail")
    script = _load_script()
    settings = script.build_settings({"ENV": "test", "TEST_DATABASE_URL": TEST_URL})
    assert settings.database_url == TEST_URL
    assert settings.env == "test"
    assert settings.auth_test_mode is True
    assert "http://localhost:5174" in settings.cors_origin_list
    assert "http://localhost:5173" not in settings.cors_origin_list
    # Hermetic worker: fake AI, no YouTube fetching, a limit that never trips across runs.
    assert settings.ai_fake is True
    assert settings.enable_yt_fetch is False
    assert settings.limit_sources_day >= 10_000
    assert settings.worker_database_url == TEST_URL


def test_cors_origins_override() -> None:
    script = _load_script()
    settings = script.build_settings(
        {"ENV": "test", "TEST_DATABASE_URL": TEST_URL, "CORS_ORIGINS": "http://localhost:9999"}
    )
    assert settings.cors_origin_list == ["http://localhost:9999"]
