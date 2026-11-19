"""Shared test fixtures. Phase 0 tests need no database."""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI

import trail.main
import trail.worker.local
from trail.config import Settings, get_settings
from trail.main import create_app


def _test_settings() -> Settings:
    # _env_file=None: never depend on (or read) a developer's repo-root .env in tests.
    return Settings(_env_file=None, env="test", cors_origins="http://localhost:5173")


@pytest.fixture(autouse=True)
def _no_real_env_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any code path that falls back to get_settings() gets .env-free test settings."""
    get_settings.cache_clear()
    monkeypatch.setattr(trail.main, "get_settings", _test_settings)
    monkeypatch.setattr(trail.worker.local, "get_settings", _test_settings)


@pytest.fixture
def settings() -> Settings:
    return _test_settings()


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c
