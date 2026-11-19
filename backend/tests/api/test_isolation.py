"""Two-user isolation (SECURITY §2, AC1.3): user B never sees or changes user A's data."""

from __future__ import annotations

import json
import re

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from trail.db.models import User
from trail.db.repositories.users import export_sections

from ..conftest import TestUser
from ..seed import count_rows_for_user, seed_full_account
from .route_registry import ID_ROUTES, LIST_ROUTES, PUBLIC_ROUTES, SELF_ROUTES, IdRoute, ListRoute

_PARAM = re.compile(r"{([^}:]+)(?::[^}]+)?}")


_HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


def _app_routes(app: FastAPI) -> set[tuple[str, str]]:
    """Every (METHOD, path) the app serves, from its OpenAPI schema.

    FastAPI 0.165 nests included routers inside ``app.routes``, so walking it misses routes; the
    schema is the public, complete view. Routes hidden with ``include_in_schema=False`` would be
    missed, so do not hide API routes.
    """
    app.openapi_schema = None  # routes may have been added after the first openapi() call
    paths: dict[str, dict[str, object]] = app.openapi()["paths"]
    return {
        (method.upper(), path)
        for path, ops in paths.items()
        for method in ops
        if method in _HTTP_METHODS
    }


def test_route_discovery_is_not_vacuous(app: FastAPI) -> None:
    routes = _app_routes(app)
    assert ("GET", "/api/v1/me") in routes
    assert ("GET", "/healthz") in routes


def _fill(path: str, value: str = "00000000-0000-4000-8000-000000000000") -> str:
    return _PARAM.sub(value, path)


# ------------------------------------------------------------------------------- meta-tests
def test_every_route_with_a_path_param_is_registered(app: FastAPI) -> None:
    registered = {r.key for r in ID_ROUTES}
    missing = {(method, path) for method, path in _app_routes(app) if "{" in path} - registered
    assert not missing, f"add these to tests/api/route_registry.py ID_ROUTES: {sorted(missing)}"


def test_unregistered_param_route_would_be_detected(app: FastAPI) -> None:
    @app.get("/api/v1/_probe/{probe_id}")
    async def _probe(probe_id: str) -> dict[str, str]:
        return {"id": probe_id}

    registered = {r.key for r in ID_ROUTES}
    unregistered = {(m, p) for m, p in _app_routes(app) if "{" in p} - registered
    assert ("GET", "/api/v1/_probe/{probe_id}") in unregistered


def test_every_route_is_classified(app: FastAPI) -> None:
    classified = (
        {r.key for r in ID_ROUTES} | {r.key for r in LIST_ROUTES} | SELF_ROUTES | PUBLIC_ROUTES
    )
    unclassified = _app_routes(app) - classified
    assert not unclassified, f"classify in tests/api/route_registry.py: {sorted(unclassified)}"
    stale = classified - _app_routes(app)
    assert not stale, f"registry lists routes the app does not have: {sorted(stale)}"


async def test_every_non_public_route_requires_auth(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    for method, path in sorted(_app_routes(app) - PUBLIC_ROUTES):
        resp = await client.request(method, _fill(path), json={})
        assert resp.status_code == 401, f"{method} {path} -> {resp.status_code}"
        assert resp.json()["error"]["code"] == "unauthorized"


# --------------------------------------------------------------------- registry-driven tests
@pytest.mark.parametrize("route", ID_ROUTES, ids=lambda r: f"{r.method} {r.path}")
async def test_user_b_gets_404_on_user_a_resource(
    api_client: httpx.AsyncClient,
    db_session: AsyncSession,
    user_a: TestUser,
    user_b: TestUser,
    route: IdRoute,
) -> None:
    params = await route.seed(db_session, user_a.id)
    path = route.path.format(**params)
    resp = await api_client.request(
        route.method, path, headers={**user_b.headers, **route.headers}, json=route.json
    )
    assert resp.status_code == 404, f"{route.method} {path} -> {resp.status_code}"
    assert resp.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize("route", LIST_ROUTES, ids=lambda r: f"{r.method} {r.path}")
async def test_user_b_list_never_contains_user_a_items(
    api_client: httpx.AsyncClient,
    db_session: AsyncSession,
    user_a: TestUser,
    user_b: TestUser,
    route: ListRoute,
) -> None:
    seeded = await route.seed(db_session, user_a.id)
    resp = await api_client.request(route.method, route.path, headers=user_b.headers)
    assert resp.status_code == 200
    assert seeded["id"] not in resp.text


# ------------------------------------------------------------------------ /me (self routes)
async def test_me_returns_only_the_callers_profile(
    api_client: httpx.AsyncClient, user_a: TestUser, user_b: TestUser
) -> None:
    a = (await api_client.get("/api/v1/me", headers=user_a.headers)).json()
    b = (await api_client.get("/api/v1/me", headers=user_b.headers)).json()
    assert a["id"] == str(user_a.id)
    assert a["email"] == user_a.email
    assert b["id"] == str(user_b.id)
    assert b["email"] == user_b.email


async def test_patch_me_only_changes_the_caller(
    api_client: httpx.AsyncClient, user_a: TestUser, user_b: TestUser
) -> None:
    resp = await api_client.patch(
        "/api/v1/me", headers=user_b.headers, json={"timezone": "Asia/Tokyo"}
    )
    assert resp.status_code == 200
    a = (await api_client.get("/api/v1/me", headers=user_a.headers)).json()
    assert a["timezone"] == "America/New_York"


async def test_export_never_contains_another_users_data(
    api_client: httpx.AsyncClient,
    db_session: AsyncSession,
    user_a: TestUser,
    user_b: TestUser,
) -> None:
    seeded_a = await seed_full_account(db_session, user_a.id)
    resp = await api_client.get("/api/v1/me/export", headers=user_b.headers)
    assert resp.status_code == 200
    text = resp.text
    assert str(user_a.id) not in text
    assert user_a.email not in text
    for row_id in seeded_a.ids.values():
        assert str(row_id) not in text
    data = json.loads(text)
    assert data["user"]["id"] == str(user_b.id)
    for section in export_sections():
        if section != "user":
            assert data[section] == [], f"B's export has rows in {section}"


async def test_delete_me_never_touches_another_user(
    api_client: httpx.AsyncClient,
    db_session: AsyncSession,
    user_a: TestUser,
    user_b: TestUser,
) -> None:
    await seed_full_account(db_session, user_a.id)
    before = await count_rows_for_user(db_session, user_a.id)
    resp = await api_client.request(
        "DELETE", "/api/v1/me", headers=user_b.headers, json={"confirm": "DELETE"}
    )
    assert resp.status_code == 204
    db_session.expire_all()
    assert await count_rows_for_user(db_session, user_a.id) == before
    assert await db_session.get(User, user_b.id) is None
