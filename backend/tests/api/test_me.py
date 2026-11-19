"""AC1.2 and AC1.5: auth on /me, settings, export and account deletion."""

from __future__ import annotations

import datetime as dt
import json
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import jwt
import pytest
import respx
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from trail.db.models import User
from trail.db.repositories.users import export_sections
from trail.services.account import SupabaseAuthAdmin

from ..conftest import TestUser, auth_headers
from ..seed import count_rows_for_user, seed_full_account

ME = "/api/v1/me"
TokenFactory = Callable[..., str]
CONFIRM = {"confirm": "DELETE"}


def _assert_envelope(resp: httpx.Response, status: int, code: str) -> None:
    assert resp.status_code == status, resp.text
    body = resp.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["message"], str)
    assert body["error"]["message"]


# ------------------------------------------------------------------------------------ auth
async def test_no_token_is_401(api_client: httpx.AsyncClient) -> None:
    resp = await api_client.get(ME)
    _assert_envelope(resp, 401, "unauthorized")
    assert resp.headers["www-authenticate"] == "Bearer"


async def test_non_bearer_scheme_is_401(api_client: httpx.AsyncClient) -> None:
    resp = await api_client.get(ME, headers={"Authorization": "Basic dXNlcjpwYXNz"})
    _assert_envelope(resp, 401, "unauthorized")


@pytest.mark.parametrize(
    ("kwargs", "label"),
    [
        ({"tamper": True}, "tampered signature"),
        ({"exp": dt.timedelta(minutes=-5)}, "expired"),
        ({"aud": "anon"}, "wrong audience"),
        ({"iss": "https://evil.example/auth/v1"}, "wrong issuer"),
        ({"role": "anon"}, "anon role"),
        ({"role": "service_role"}, "service role"),
        ({"role": None}, "no role"),
    ],
)
async def test_invalid_tokens_are_401(
    api_client: httpx.AsyncClient,
    make_token: TokenFactory,
    db_session: AsyncSession,
    kwargs: dict[str, Any],
    label: str,
) -> None:
    sub = uuid.uuid4()
    resp = await api_client.get(ME, headers=auth_headers(make_token(sub, **kwargs)))
    _assert_envelope(resp, 401, "unauthorized")
    assert await db_session.get(User, sub) is None, "a rejected token must not provision a user"


async def test_hs256_token_is_401(api_client: httpx.AsyncClient, make_token: TokenFactory) -> None:
    token = make_token(
        uuid.uuid4(), algorithm="HS256", key="an-hmac-secret-that-is-at-least-32-bytes"
    )
    _assert_envelope(await api_client.get(ME, headers=auth_headers(token)), 401, "unauthorized")


async def test_alg_none_token_is_401(
    api_client: httpx.AsyncClient, make_token: TokenFactory
) -> None:
    valid = make_token(uuid.uuid4())
    payload = jwt.decode(valid, options={"verify_signature": False})
    header = jwt.utils.base64url_encode(b'{"alg":"none","typ":"JWT"}').decode()
    body = jwt.utils.base64url_encode(json.dumps(payload).encode()).decode()
    resp = await api_client.get(ME, headers=auth_headers(f"{header}.{body}."))
    _assert_envelope(resp, 401, "unauthorized")


async def test_token_signed_by_another_key_is_401(
    api_client: httpx.AsyncClient, make_token: TokenFactory
) -> None:
    from cryptography.hazmat.primitives.asymmetric import rsa

    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = make_token(uuid.uuid4(), key=other)
    _assert_envelope(await api_client.get(ME, headers=auth_headers(token)), 401, "unauthorized")


async def test_valid_token_returns_profile_and_creates_user(
    api_client: httpx.AsyncClient, make_token: TokenFactory, db_session: AsyncSession
) -> None:
    sub = uuid.uuid4()
    assert await db_session.get(User, sub) is None
    resp = await api_client.get(ME, headers=auth_headers(make_token(sub, "new@example.com")))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["id"] == str(sub)
    assert body["email"] == "new@example.com"
    assert body["timezone"] == "America/New_York"
    assert body["daily_new_card_limit"] == 20
    assert body["desired_retention"] == 0.9
    assert "created_at" in body
    assert await db_session.get(User, sub) is not None


async def test_jit_provisioning_is_idempotent(
    api_client: httpx.AsyncClient, make_token: TokenFactory, db_session: AsyncSession
) -> None:
    sub = uuid.uuid4()
    headers = auth_headers(make_token(sub))
    for _ in range(3):
        assert (await api_client.get(ME, headers=headers)).status_code == 200
    count = await db_session.scalar(select(func.count()).select_from(User).where(User.id == sub))
    assert count == 1


async def test_user_id_comes_from_token_not_body(
    api_client: httpx.AsyncClient, user_a: TestUser, user_b: TestUser
) -> None:
    resp = await api_client.patch(ME, headers=user_a.headers, json={"id": str(user_b.id)})
    _assert_envelope(resp, 422, "validation_error")


# ------------------------------------------------------------------------------- PATCH /me
async def test_patch_updates_settings(
    api_client: httpx.AsyncClient, user_a: TestUser, db_session: AsyncSession
) -> None:
    resp = await api_client.patch(
        ME,
        headers=user_a.headers,
        json={"timezone": "Europe/Berlin", "daily_new_card_limit": 35, "desired_retention": 0.85},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["timezone"] == "Europe/Berlin"
    assert body["daily_new_card_limit"] == 35
    assert body["desired_retention"] == 0.85

    again = (await api_client.get(ME, headers=user_a.headers)).json()
    assert again == body


async def test_patch_is_partial(api_client: httpx.AsyncClient, user_a: TestUser) -> None:
    resp = await api_client.patch(ME, headers=user_a.headers, json={"daily_new_card_limit": 0})
    assert resp.status_code == 200
    body = resp.json()
    assert body["daily_new_card_limit"] == 0
    assert body["timezone"] == "America/New_York"
    assert body["desired_retention"] == 0.9


@pytest.mark.parametrize("value", [0.7, 0.97, 0.9])
async def test_patch_retention_bounds_accepted(
    api_client: httpx.AsyncClient, user_a: TestUser, value: float
) -> None:
    resp = await api_client.patch(ME, headers=user_a.headers, json={"desired_retention": value})
    assert resp.status_code == 200
    assert resp.json()["desired_retention"] == value


@pytest.mark.parametrize(
    "body",
    [
        {"timezone": "Mars/Olympus_Mons"},
        {"timezone": "../../etc/passwd"},
        {"timezone": ""},
        {"timezone": None},
        {"daily_new_card_limit": -1},
        {"daily_new_card_limit": 201},
        {"daily_new_card_limit": "20"},
        {"daily_new_card_limit": 2.5},
        {"daily_new_card_limit": None},
        {"desired_retention": 0.69},
        {"desired_retention": 0.98},
        {"desired_retention": None},
        {"email": "hijack@example.com"},
        {"unknown": 1},
    ],
)
async def test_patch_validation_errors(
    api_client: httpx.AsyncClient, user_a: TestUser, body: dict[str, Any]
) -> None:
    resp = await api_client.patch(ME, headers=user_a.headers, json=body)
    _assert_envelope(resp, 422, "validation_error")


async def test_patch_requires_auth(api_client: httpx.AsyncClient) -> None:
    resp = await api_client.patch(ME, json={"daily_new_card_limit": 10})
    _assert_envelope(resp, 401, "unauthorized")


# ------------------------------------------------------------------------------ GET export
async def test_export_contains_every_section(
    api_client: httpx.AsyncClient, user_a: TestUser, db_session: AsyncSession
) -> None:
    seeded = await seed_full_account(db_session, user_a.id)
    resp = await api_client.get(f"{ME}/export", headers=user_a.headers)
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("application/json")
    assert resp.headers["content-disposition"].startswith('attachment; filename="trail-export-')
    assert resp.headers["cache-control"] == "no-store"

    data = resp.json()  # must be one valid JSON document
    assert data["format"] == "trail-export"
    assert data["version"] == 1
    for section in export_sections():
        assert section in data, f"missing section {section}"
    assert data["user"]["id"] == str(user_a.id)
    assert data["user"]["email"] == user_a.email

    for table, row_id in seeded.ids.items():
        rows = data[table]
        assert isinstance(rows, list)
        assert rows, f"{table} is empty"
        key = {"concept_mentions": "concept_id", "usage_daily": "user_id"}.get(table, "id")
        assert str(row_id) in {r[key] for r in rows}, f"{table} row missing"
        for row in rows:
            assert row["user_id"] == str(user_a.id)
            assert "embedding" not in row
            assert "tsv" not in row

    assert data["llm_calls"][0]["cost_usd_est"] == pytest.approx(0.000123)
    assert data["sources"][0]["kind"] == "text_note"
    assert data["concepts"][0]["status"] == "active"


async def test_export_of_empty_account_has_empty_sections(
    api_client: httpx.AsyncClient, user_a: TestUser
) -> None:
    data = (await api_client.get(f"{ME}/export", headers=user_a.headers)).json()
    for section in export_sections():
        if section != "user":
            assert data[section] == []


async def test_export_requires_auth(api_client: httpx.AsyncClient) -> None:
    _assert_envelope(await api_client.get(f"{ME}/export"), 401, "unauthorized")


# -------------------------------------------------------------------------------- DELETE /me
async def test_delete_removes_every_row_and_returns_204(
    api_client: httpx.AsyncClient,
    user_a: TestUser,
    user_b: TestUser,
    db_session: AsyncSession,
) -> None:
    await seed_full_account(db_session, user_a.id)
    await seed_full_account(db_session, user_b.id)
    before = await count_rows_for_user(db_session, user_a.id)
    assert all(n >= 1 for n in before.values()), before
    b_before = await count_rows_for_user(db_session, user_b.id)

    resp = await api_client.request(
        "DELETE", ME, headers=user_a.headers, json={"confirm": "DELETE"}
    )
    assert resp.status_code == 204, resp.text
    assert resp.content == b""

    db_session.expire_all()
    after = await count_rows_for_user(db_session, user_a.id)
    assert after == dict.fromkeys(before, 0), f"rows left for deleted user: {after}"
    assert await count_rows_for_user(db_session, user_b.id) == b_before


@pytest.mark.parametrize(
    "body",
    [None, {}, {"confirm": "delete"}, {"confirm": "yes"}, {"confirm": True}],
)
async def test_delete_requires_exact_confirmation(
    api_client: httpx.AsyncClient,
    user_a: TestUser,
    db_session: AsyncSession,
    body: dict[str, Any] | None,
) -> None:
    kwargs: dict[str, Any] = {} if body is None else {"json": body}
    resp = await api_client.request("DELETE", ME, headers=user_a.headers, **kwargs)
    _assert_envelope(resp, 422, "validation_error")
    assert await db_session.get(User, user_a.id) is not None


async def test_delete_requires_auth(api_client: httpx.AsyncClient) -> None:
    resp = await api_client.request("DELETE", ME, json={"confirm": "DELETE"})
    _assert_envelope(resp, 401, "unauthorized")


SUPABASE = "https://proj-ref.supabase.co"


def _use_real_admin(app: FastAPI, key: str = "service-role-test-key") -> None:
    app.state.auth_admin = SupabaseAuthAdmin(SUPABASE, SecretStr(key))


@respx.mock
async def test_delete_calls_supabase_admin_api(
    api_app: FastAPI, api_client: httpx.AsyncClient, user_a: TestUser
) -> None:
    _use_real_admin(api_app)
    route = respx.delete(f"{SUPABASE}/auth/v1/admin/users/{user_a.id}").mock(
        return_value=httpx.Response(200, json={})
    )
    resp = await api_client.request(
        "DELETE", ME, headers=user_a.headers, json={"confirm": "DELETE"}
    )
    assert resp.status_code == 204
    assert route.call_count == 1
    sent = route.calls.last.request
    assert sent.headers["apikey"] == "service-role-test-key"
    assert sent.headers["authorization"] == "Bearer service-role-test-key"


@respx.mock
async def test_delete_treats_missing_auth_user_as_done(
    api_app: FastAPI, api_client: httpx.AsyncClient, user_a: TestUser
) -> None:
    _use_real_admin(api_app)
    respx.delete(f"{SUPABASE}/auth/v1/admin/users/{user_a.id}").mock(
        return_value=httpx.Response(404, json={"msg": "User not found"})
    )
    resp = await api_client.request(
        "DELETE", ME, headers=user_a.headers, json={"confirm": "DELETE"}
    )
    assert resp.status_code == 204


@respx.mock
@pytest.mark.parametrize(
    "mock",
    [
        {"return_value": httpx.Response(500, text="provider stack trace secret-detail")},
        {"return_value": httpx.Response(401, json={"msg": "invalid JWT secret-detail"})},
        {"side_effect": httpx.ConnectTimeout("secret-detail")},
    ],
)
async def test_delete_admin_failure_is_502_after_data_deleted(
    api_app: FastAPI,
    api_client: httpx.AsyncClient,
    user_a: TestUser,
    db_session: AsyncSession,
    mock: dict[str, Any],
) -> None:
    await seed_full_account(db_session, user_a.id)
    _use_real_admin(api_app)
    respx.delete(f"{SUPABASE}/auth/v1/admin/users/{user_a.id}").mock(**mock)

    resp = await api_client.request(
        "DELETE", ME, headers=user_a.headers, json={"confirm": "DELETE"}
    )
    _assert_envelope(resp, 502, "account_delete_incomplete")
    assert "secret-detail" not in resp.text
    assert "service-role-test-key" not in resp.text

    db_session.expire_all()
    assert set((await count_rows_for_user(db_session, user_a.id)).values()) == {0}


@respx.mock
async def test_delete_retry_after_admin_failure_is_idempotent(
    api_app: FastAPI, api_client: httpx.AsyncClient, user_a: TestUser, db_session: AsyncSession
) -> None:
    _use_real_admin(api_app)
    respx.delete(f"{SUPABASE}/auth/v1/admin/users/{user_a.id}").mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json={})]
    )
    body = {"confirm": "DELETE"}
    first = await api_client.request("DELETE", ME, headers=user_a.headers, json=body)
    assert first.status_code == 502
    second = await api_client.request("DELETE", ME, headers=user_a.headers, json=body)
    assert second.status_code == 204
    db_session.expire_all()
    assert await db_session.get(User, user_a.id) is None


async def test_delete_without_service_role_key_is_502(
    api_app: FastAPI, api_client: httpx.AsyncClient, user_a: TestUser
) -> None:
    _use_real_admin(api_app, key="")
    resp = await api_client.request(
        "DELETE", ME, headers=user_a.headers, json={"confirm": "DELETE"}
    )
    _assert_envelope(resp, 502, "account_delete_incomplete")
