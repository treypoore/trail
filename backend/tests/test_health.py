from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI


async def test_healthz_returns_ok(client: httpx.AsyncClient) -> None:
    resp = await client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


async def test_healthz_sets_generated_request_id(client: httpx.AsyncClient) -> None:
    resp = await client.get("/healthz")
    assert resp.headers.get("X-Request-ID")


async def test_healthz_echoes_valid_incoming_request_id(client: httpx.AsyncClient) -> None:
    resp = await client.get("/healthz", headers={"X-Request-ID": "abc-123"})
    assert resp.headers["X-Request-ID"] == "abc-123"


async def test_malformed_incoming_request_id_is_replaced(client: httpx.AsyncClient) -> None:
    resp = await client.get("/healthz", headers={"X-Request-ID": "bad id\twith spaces"})
    rid = resp.headers["X-Request-ID"]
    assert rid
    assert rid != "bad id\twith spaces"


async def test_unknown_route_returns_error_envelope(client: httpx.AsyncClient) -> None:
    resp = await client.get("/does-not-exist")
    assert resp.status_code == 404
    body = resp.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == "not_found"
    assert isinstance(body["error"]["message"], str)
    assert resp.headers.get("X-Request-ID")


async def test_method_not_allowed_returns_error_envelope(client: httpx.AsyncClient) -> None:
    resp = await client.post("/healthz")
    assert resp.status_code == 405
    assert resp.json()["error"]["code"] == "method_not_allowed"


async def test_validation_error_returns_envelope_without_echoing_input(app: FastAPI) -> None:
    @app.get("/_test/items/{item_id}")
    async def _item(item_id: int) -> dict[str, int]:
        return {"item_id": item_id}

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        resp = await c.get("/_test/items/secret-value")
    assert resp.status_code == 422
    body = resp.json()
    assert body["error"]["code"] == "validation_error"
    assert "secret-value" not in body["error"]["message"]


async def test_unhandled_exception_returns_500_envelope_without_trace(app: FastAPI) -> None:
    @app.get("/_test/boom")
    async def _boom() -> None:
        raise RuntimeError("internal detail that must not leak")

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        resp = await c.get("/_test/boom", headers={"X-Request-ID": "req-500"})
    assert resp.status_code == 500
    assert resp.json() == {
        "error": {"code": "internal_error", "message": "An unexpected error occurred."}
    }
    assert "internal detail" not in resp.text
    assert "Traceback" not in resp.text
    assert resp.headers.get("X-Request-ID") == "req-500"


async def test_cors_allows_configured_origin_only(client: httpx.AsyncClient) -> None:
    ok = await client.options(
        "/healthz",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert ok.status_code == 200
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "access-control-allow-credentials" not in ok.headers

    bad = await client.options(
        "/healthz",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert bad.headers.get("access-control-allow-origin") is None


async def test_cors_preflight_allows_idempotency_key_without_credentials(
    client: httpx.AsyncClient,
) -> None:
    resp = await client.options(
        "/healthz",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization, content-type, idempotency-key",
        },
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
    allowed = resp.headers["access-control-allow-headers"].lower()
    for header in ("authorization", "content-type", "idempotency-key", "x-request-id"):
        assert header in allowed
    methods = {m.strip() for m in resp.headers["access-control-allow-methods"].split(",")}
    assert {"GET", "POST", "PATCH", "DELETE"} <= methods
    assert "PUT" not in methods
    assert "access-control-allow-credentials" not in resp.headers


async def test_cors_preflight_rejects_unlisted_method(client: httpx.AsyncClient) -> None:
    resp = await client.options(
        "/healthz",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "PUT"},
    )
    assert resp.status_code == 400


async def test_unhandled_500_carries_cors_headers_envelope_and_request_id(app: FastAPI) -> None:
    @app.get("/_test/boom-cors")
    async def _boom() -> None:
        raise RuntimeError("internal detail that must not leak")

    # raise_app_exceptions=True: the middleware must fully handle the error itself.
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        resp = await c.get(
            "/_test/boom-cors",
            headers={"Origin": "http://localhost:5173", "X-Request-ID": "req-cors-500"},
        )
    assert resp.status_code == 500
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert resp.headers.get("content-type") == "application/json"
    assert resp.json() == {
        "error": {"code": "internal_error", "message": "An unexpected error occurred."}
    }
    assert resp.headers.get("X-Request-ID") == "req-cors-500"
    assert "internal detail" not in resp.text


async def test_unhandled_exception_logged_exactly_once(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    import trail.middleware

    calls: list[str] = []

    class _SpyLog:
        def exception(self, event: str, **_: object) -> None:
            calls.append(event)

        def info(self, *_: object, **__: object) -> None:
            pass

    monkeypatch.setattr(trail.middleware, "log", _SpyLog())

    @app.get("/_test/boom-once")
    async def _boom() -> None:
        raise RuntimeError("x")

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        resp = await c.get("/_test/boom-once")
    assert resp.status_code == 500
    assert calls == ["unhandled_exception"]
