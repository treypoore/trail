"""Shared test fixtures. Phase 0 tests need no database."""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI

from trail.config import Settings
from trail.main import create_app


@pytest.fixture
def settings() -> Settings:
    # _env_file=None: never depend on (or read) a developer's repo-root .env in tests.
    return Settings(_env_file=None, env="test", cors_origins="http://localhost:5173")


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c
