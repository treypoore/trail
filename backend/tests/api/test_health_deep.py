"""/healthz?deep=1 and the security headers."""

from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI


async def test_shallow_healthz_is_unchanged_and_needs_no_db(client: httpx.AsyncClient) -> None:
    resp = await client.get("/healthz")
    assert resp.json() == {"status": "ok"}


async def test_deep_healthz_checks_db_and_pgvector(api_client: httpx.AsyncClient) -> None:
    resp = await api_client.get("/healthz", params={"deep": 1})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["db"] == "ok"
    assert body["pgvector"][0].isdigit()  # e.g. "0.8.0"
    assert set(body) == {"status", "db", "pgvector"}


async def test_deep_healthz_db_failure_is_503_envelope_without_details(
    app: FastAPI,
) -> None:
    class _Broken:
        def __call__(self) -> _Broken:
            return self

        async def __aenter__(self) -> None:
            raise ConnectionRefusedError("postgresql://trail:hunter2@db:5432/trail")

        async def __aexit__(self, *_a: object) -> None:
            return None

    import trail.api.routes.health as health

    original = health.get_session_factory
    health.get_session_factory = lambda _request: _Broken()  # type: ignore[assignment]
    try:
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            resp = await c.get("/healthz?deep=1")
    finally:
        health.get_session_factory = original
    assert resp.status_code == 503
    assert resp.json() == {
        "error": {"code": "service_unavailable", "message": "A dependency is unavailable."}
    }
    assert "hunter2" not in resp.text


@pytest.mark.parametrize("path", ["/healthz", "/does-not-exist"])
async def test_security_headers_on_every_response(client: httpx.AsyncClient, path: str) -> None:
    resp = await client.get(path)
    assert resp.headers["strict-transport-security"].startswith("max-age=")
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert resp.headers["x-frame-options"] == "DENY"


async def test_security_headers_on_cors_preflight(client: httpx.AsyncClient) -> None:
    resp = await client.options(
        "/healthz",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert resp.headers["x-frame-options"] == "DENY"
