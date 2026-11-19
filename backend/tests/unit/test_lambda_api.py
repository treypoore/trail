"""API Lambda entrypoint: Mangum + FastAPI with hand-built API Gateway HTTP API v2 events."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

import trail.lambda_api
import trail.main
from trail.config import Settings

from ..conftest import _wire_test_auth
from ..lambda_events import apigw_v2_event


@pytest.fixture
def lambda_app(
    settings: Settings, test_private_key: rsa.RSAPrivateKey, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """Cold-start the adapter against a test-mode app (real create_app, test settings)."""
    real_create_app = trail.main.create_app

    def _create() -> Any:
        app = real_create_app(settings.model_copy(update={"db_nullpool": True}))
        _wire_test_auth(app, test_private_key, settings)
        return app

    monkeypatch.setattr(trail.main, "create_app", _create)
    monkeypatch.setattr(trail.lambda_api, "_adapter", None)
    yield
    monkeypatch.setattr(trail.lambda_api, "_adapter", None)


def test_importing_the_module_builds_nothing() -> None:
    import importlib

    mod = importlib.reload(trail.lambda_api)
    assert mod._adapter is None


@pytest.mark.usefixtures("lambda_app")
def test_healthz_through_mangum() -> None:
    resp = trail.lambda_api.handler(apigw_v2_event("GET", "/healthz"), None)
    assert resp["statusCode"] == 200
    assert json.loads(resp["body"]) == {"status": "ok"}
    assert resp["headers"]["x-content-type-options"] == "nosniff"


@pytest.mark.usefixtures("lambda_app")
def test_adapter_is_built_once_per_cold_start() -> None:
    trail.lambda_api.handler(apigw_v2_event("GET", "/healthz"), None)
    first = trail.lambda_api._adapter
    trail.lambda_api.handler(apigw_v2_event("GET", "/healthz"), None)
    assert first is not None
    assert trail.lambda_api._adapter is first


@pytest.mark.usefixtures("lambda_app")
def test_cors_preflight_is_answered_by_fastapi() -> None:
    event = apigw_v2_event(
        "OPTIONS",
        "/api/v1/me",
        headers={
            "origin": "http://localhost:5173",
            "access-control-request-method": "GET",
            "access-control-request-headers": "authorization",
        },
    )
    resp = trail.lambda_api.handler(event, None)
    assert resp["statusCode"] == 200
    assert resp["headers"]["access-control-allow-origin"] == "http://localhost:5173"


@pytest.mark.usefixtures("lambda_app")
def test_unauthenticated_me_is_the_401_envelope() -> None:
    resp = trail.lambda_api.handler(apigw_v2_event("GET", "/api/v1/me"), None)
    assert resp["statusCode"] == 401
    assert json.loads(resp["body"])["error"]["code"] == "unauthorized"


@pytest.mark.usefixtures("lambda_app")
def test_authenticated_me_through_mangum(
    migrated_db: str, make_token: Callable[..., str], settings: Settings
) -> None:
    user_id = uuid.uuid4()
    email = f"lambda-{user_id.hex[:8]}@example.com"
    token = make_token(user_id, email)
    try:
        resp = trail.lambda_api.handler(
            apigw_v2_event("GET", "/api/v1/me", headers={"authorization": f"Bearer {token}"}),
            None,
        )
        assert resp["statusCode"] == 200, resp["body"]
        body = json.loads(resp["body"])
        assert body["email"] == email
        assert body["id"] == str(user_id)
    finally:
        asyncio.run(_delete_user(migrated_db, user_id))


async def _delete_user(url: str, user_id: uuid.UUID) -> None:
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM app.users WHERE id = :i"), {"i": user_id})
    finally:
        await engine.dispose()
