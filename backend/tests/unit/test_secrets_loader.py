"""Secrets Manager loader and the load_settings() merge (boto3 stubbed, no network)."""

from __future__ import annotations

import json
from typing import Any

import pytest

import trail.config as config
from trail.config import Settings, load_settings
from trail.secrets import SecretsLoadError, fetch_secret_values


class _StubSecretsClient:
    def __init__(self, response: Any = None, error: Exception | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self._response = response
        self._error = error

    def get_secret_value(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self._error is not None:
            raise self._error
        return self._response


def _factory(client: _StubSecretsClient) -> Any:
    return lambda _region: client


def test_fetch_returns_lowercased_string_values() -> None:
    client = _StubSecretsClient({"SecretString": json.dumps({"OPENAI_API_KEY": "k1", "N": 3})})
    values = fetch_secret_values("trail/prod/app", "us-east-2", client_factory=_factory(client))
    assert values == {"openai_api_key": "k1", "n": "3"}
    assert client.calls == [{"SecretId": "trail/prod/app"}]


def test_missing_secret_fails_clearly_without_values() -> None:
    err = Exception("boom")
    err.response = {"Error": {"Code": "ResourceNotFoundException"}}  # type: ignore[attr-defined]
    with pytest.raises(SecretsLoadError, match=r"trail/prod/app.*ResourceNotFoundException"):
        fetch_secret_values(
            "trail/prod/app", "us-east-2", client_factory=_factory(_StubSecretsClient(error=err))
        )


@pytest.mark.parametrize("secret_string", [None, "", "not json", "[1, 2]"])
def test_bad_secret_payloads_are_rejected(secret_string: str | None) -> None:
    client = _StubSecretsClient({"SecretString": secret_string})
    with pytest.raises(SecretsLoadError):
        fetch_secret_values("s", "us-east-2", client_factory=_factory(client))


def test_load_settings_without_secret_id_never_calls_aws(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("must not call AWS")

    monkeypatch.setattr("trail.secrets.fetch_secret_values", boom)
    monkeypatch.setattr(config, "Settings", lambda: Settings(_env_file=None))
    assert load_settings().aws_secret_id == ""


def test_load_settings_merges_secret_over_env(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, str]] = []

    def fake_fetch(secret_id: str, region: str) -> dict[str, str]:
        calls.append((secret_id, region))
        return {
            "anthropic_api_key": "sk-ant-secret",
            "database_url": "postgresql+asyncpg://u:p@db:6543/postgres",
            "supabase_url": "https://abc.supabase.co",
            "env": "local",  # protected: a secret cannot change it
            "auth_test_mode": "true",  # protected
            "unknown_key": "ignored",
        }

    monkeypatch.setattr("trail.secrets.fetch_secret_values", fake_fetch)
    base = Settings(_env_file=None, aws_secret_id="trail/prod/app", env="prod")
    monkeypatch.setattr(config, "Settings", _SettingsProxy(base))
    loaded = load_settings()
    assert calls == [("trail/prod/app", "us-east-2")]
    assert loaded.anthropic_api_key.get_secret_value() == "sk-ant-secret"
    assert loaded.database_url.endswith("@db:6543/postgres")
    assert loaded.supabase_url == "https://abc.supabase.co"
    assert loaded.auth_test_mode is False
    assert "sk-ant-secret" not in repr(loaded)
    assert "u:p@" not in repr(loaded)


def test_invalid_secret_value_error_names_the_field_not_the_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "trail.secrets.fetch_secret_values", lambda *_a: {"embedding_dim": "super-secret-text"}
    )
    base = Settings(_env_file=None, aws_secret_id="s")
    monkeypatch.setattr(config, "Settings", _SettingsProxy(base))
    with pytest.raises(SecretsLoadError) as info:
        load_settings()
    assert "embedding_dim" in str(info.value)
    assert "super-secret-text" not in str(info.value)


class _SettingsProxy:
    """Stands in for the Settings class: no-arg call = env-derived base, kwargs = real Settings
    built without reading any .env file."""

    def __init__(self, base: Settings) -> None:
        self._base = base
        self.model_fields = Settings.model_fields

    def __call__(self, **kwargs: Any) -> Settings:
        if not kwargs:
            return self._base
        return Settings(_env_file=None, **{**self._base.model_dump(), **kwargs})
