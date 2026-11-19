from __future__ import annotations

import pytest
from pydantic import ValidationError

from trail.config import ENV_FILE, REPO_ROOT, Settings
from trail.main import UnsafeConfigError, create_app


def test_defaults_boot_without_env_file(monkeypatch: pytest.MonkeyPatch) -> None:
    # Simulate a clean clone: no .env file AND no process env (CI sets ENV=test).
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    s = Settings(_env_file=None)
    assert s.env == "local"
    assert s.auth_test_mode is False
    assert s.embedding_dim == 1536


def test_auth_test_mode_refused_outside_test_env() -> None:
    with pytest.raises(ValidationError, match="AUTH_TEST_MODE"):
        Settings(_env_file=None, env="local", auth_test_mode=True)


def test_auth_test_mode_refused_in_prod_via_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENV", "prod")
    monkeypatch.setenv("AUTH_TEST_MODE", "true")
    with pytest.raises(ValidationError, match="AUTH_TEST_MODE"):
        Settings(_env_file=None)


def test_auth_test_mode_allowed_in_test_env() -> None:
    assert Settings(_env_file=None, env="test", auth_test_mode=True).auth_test_mode is True


def test_create_app_refuses_unsafe_constructed_settings() -> None:
    unsafe = Settings.model_construct(env="local", auth_test_mode=True)
    with pytest.raises(UnsafeConfigError):
        create_app(unsafe)


def test_cors_origins_parsed_and_wildcard_dropped() -> None:
    s = Settings(
        _env_file=None,
        cors_origins=" http://localhost:5173 , https://main.example.amplifyapp.com/ ,*,",
    )
    assert s.cors_origin_list == ["http://localhost:5173", "https://main.example.amplifyapp.com"]


def test_worker_database_url_falls_back() -> None:
    s = Settings(_env_file=None, database_url="postgresql+asyncpg://a/b", database_url_worker="")
    assert s.worker_database_url == "postgresql+asyncpg://a/b"


def test_worker_database_url_falls_back_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL_WORKER", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@pooler.example:6543/postgres")
    s = Settings(_env_file=None)
    assert s.database_url_worker == ""
    assert s.worker_database_url == "postgresql+asyncpg://u:p@pooler.example:6543/postgres"


def test_worker_database_url_prefers_explicit_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://a/main")
    monkeypatch.setenv("DATABASE_URL_WORKER", "postgresql+asyncpg://a/worker")
    assert Settings(_env_file=None).worker_database_url == "postgresql+asyncpg://a/worker"


def test_secrets_and_db_urls_hidden_from_repr() -> None:
    s = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://u:dbpass-1@h/db",
        database_url_worker="postgresql+asyncpg://u:dbpass-2@h/db",
        test_database_url="postgresql+asyncpg://u:dbpass-3@h/db",
        anthropic_api_key="sk-ant-secret",
    )
    text = repr(s) + str(s)
    for secret in ("dbpass-1", "dbpass-2", "dbpass-3", "sk-ant-secret"):
        assert secret not in text


def test_importing_main_builds_no_app_or_settings() -> None:
    import trail.main

    assert not hasattr(trail.main, "app"), "use uvicorn --factory trail.main:create_app"


def test_env_file_resolves_to_repo_root() -> None:
    assert ENV_FILE == REPO_ROOT / ".env"
    assert (REPO_ROOT / ".env.example").is_file()
