"""Error-envelope paths not exercised through /healthz: AppError, HTTPException variants."""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI, HTTPException

from trail.errors import AppError, NotFoundError, code_for_status


@pytest.fixture
async def routed(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    @app.get("/_test/app-error")
    async def _app_error() -> None:
        raise AppError("source_limit", "Daily source limit reached.", 429)

    @app.get("/_test/not-found")
    async def _not_found() -> None:
        raise NotFoundError()

    @app.get("/_test/unauthorized")
    async def _unauth() -> None:
        raise HTTPException(401, "Missing token", headers={"WWW-Authenticate": "Bearer"})

    @app.get("/_test/dict-detail")
    async def _dict_detail() -> None:
        raise HTTPException(409, detail={"internal": "provider body"})

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


async def test_app_error_maps_to_its_code_status_and_message(routed: httpx.AsyncClient) -> None:
    resp = await routed.get("/_test/app-error", headers={"X-Request-ID": "rid-1"})
    assert resp.status_code == 429
    assert resp.json() == {
        "error": {"code": "source_limit", "message": "Daily source limit reached."}
    }
    assert resp.headers["X-Request-ID"] == "rid-1"


async def test_not_found_error_is_404_envelope(routed: httpx.AsyncClient) -> None:
    resp = await routed.get("/_test/not-found")
    assert resp.status_code == 404
    assert resp.json() == {"error": {"code": "not_found", "message": "Resource not found"}}


async def test_http_exception_headers_are_preserved(routed: httpx.AsyncClient) -> None:
    resp = await routed.get("/_test/unauthorized")
    assert resp.status_code == 401
    assert resp.json() == {"error": {"code": "unauthorized", "message": "Missing token"}}
    assert resp.headers["WWW-Authenticate"] == "Bearer"


async def test_non_string_detail_is_not_echoed(routed: httpx.AsyncClient) -> None:
    resp = await routed.get("/_test/dict-detail")
    assert resp.status_code == 409
    assert resp.json() == {"error": {"code": "conflict", "message": "Conflict"}}
    assert "provider body" not in resp.text


async def test_malformed_json_body_is_validation_envelope(app: FastAPI) -> None:
    @app.post("/_test/echo")
    async def _echo(payload: dict[str, str]) -> dict[str, str]:
        return payload

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        resp = await c.post(
            "/_test/echo",
            content=b'{"note": "secret-token-123"',
            headers={"Content-Type": "application/json"},
        )
    assert resp.status_code == 422
    body = resp.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == "validation_error"
    assert "secret-token-123" not in resp.text


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (404, "not_found"),
        (418, "http_error"),
        (502, "internal_error"),
        (503, "service_unavailable"),
    ],
)
def test_code_for_status(status: int, code: str) -> None:
    assert code_for_status(status) == code
