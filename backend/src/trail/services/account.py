"""Account service: JIT provisioning, profile settings, export and account deletion.

``SUPABASE_SERVICE_ROLE_KEY`` is used only here (SECURITY §6), to delete the Supabase auth user.
"""

from __future__ import annotations

import datetime as dt
import json
import uuid
from decimal import Decimal
from enum import Enum
from typing import Any, Protocol

import httpx
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from trail.config import Settings
from trail.db.models import User
from trail.db.repositories.users import UserRepository, export_sections
from trail.db.session import SessionFactory
from trail.errors import AppError, NotFoundError
from trail.logging import get_logger

log = get_logger("trail.services.account")

EXPORT_FORMAT = "trail-export"
EXPORT_VERSION = 1
# API Gateway HTTP API / Lambda responses top out near 6 MB; stay clear of it.
EXPORT_MAX_BYTES = 5 * 1024 * 1024
EXPORT_NOTES = (
    "chunks.text is omitted to keep the export small: it equals "
    "sources.raw_text[chunks.start_char:chunks.end_char]. Embeddings are not exported."
)
ADMIN_TIMEOUT_SECONDS = 10.0


# --------------------------------------------------------------------------- profile/settings
class AccountDeletedError(Exception):
    """The caller's account was deleted (tombstoned); its tokens must not re-create it."""


async def provision_user(session: AsyncSession, user_id: uuid.UUID, email: str) -> None:
    """Ensure ``app.users`` exists for a verified caller (JIT provisioning).

    Reads first, so the common case is one SELECT and no write. A missing row is created with
    ``INSERT ... ON CONFLICT DO NOTHING`` (safe under concurrent first requests), unless the id
    is tombstoned, in which case :class:`AccountDeletedError` is raised and nothing is written.
    """
    repo = UserRepository(session)
    if await repo.get(user_id) is not None:
        return
    if await repo.is_tombstoned(user_id):
        raise AccountDeletedError(str(user_id))
    await repo.upsert(user_id, email)
    await session.commit()


async def get_profile(session: AsyncSession, user_id: uuid.UUID) -> User:
    user = await UserRepository(session).get(user_id)
    if user is None:
        raise NotFoundError("Account not found")
    return user


async def update_settings(
    session: AsyncSession, user_id: uuid.UUID, changes: dict[str, Any]
) -> User:
    """Apply already-validated settings changes (see ``api.schemas.me.MeUpdate``)."""
    if "desired_retention" in changes:
        changes = {**changes, "desired_retention": Decimal(str(changes["desired_retention"]))}
    user = await UserRepository(session).update_settings(user_id, changes)
    if user is None:
        raise NotFoundError("Account not found")
    await session.commit()
    return user


# ------------------------------------------------------------------------------------- export
def _json_default(value: Any) -> Any:
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, dt.datetime | dt.date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, Enum):
        return value.value
    raise TypeError(f"not JSON serializable: {type(value).__name__}")


def _dumps(value: Any) -> str:
    return json.dumps(value, default=_json_default, ensure_ascii=False, separators=(",", ":"))


async def build_export(
    session_factory: SessionFactory,
    user_id: uuid.UUID,
    *,
    now: dt.datetime | None = None,
    max_bytes: int = EXPORT_MAX_BYTES,
) -> bytes:
    """The user's data as one JSON document, capped at ``max_bytes``.

    Shape: ``{"format", "version", "exported_at", "notes", "user": {...}, "<table>": [...], ...}``
    with a key for every section even when empty. API Gateway + Lambda cannot return more than
    about 6 MB, so the document is built in memory and rejected with 413 ``export_too_large``
    as soon as it passes the cap, rather than failing halfway through a stream.
    ``chunks.text`` is left out (it is ``sources.raw_text[start_char:end_char]``).
    """
    exported_at = (now or dt.datetime.now(dt.UTC)).isoformat()
    header = {
        "format": EXPORT_FORMAT,
        "version": EXPORT_VERSION,
        "exported_at": exported_at,
        "notes": EXPORT_NOTES,
    }
    parts: list[str] = [_dumps(header)[:-1]]  # open the top-level object, keep it unclosed
    size = len(parts[0].encode())

    def add(piece: str) -> None:
        nonlocal size
        parts.append(piece)
        size += len(piece.encode())
        if size > max_bytes:
            raise AppError(
                "export_too_large",
                "Your data is too large to export in one download. "
                "Delete some sources or contact support for a full export.",
                413,
            )

    async with session_factory() as session:
        repo = UserRepository(session)
        for section in export_sections():
            if section == "user":
                profile: dict[str, Any] | None = None
                async for row in repo.export(user_id, section):
                    profile = row
                add(f",{_dumps(section)}:{_dumps(profile)}")
                continue
            add(f",{_dumps(section)}:[")
            first = True
            async for row in repo.export(user_id, section):
                add(("" if first else ",") + _dumps(row))
                first = False
            add("]")
    add("}")
    return "".join(parts).encode()


# ------------------------------------------------------------------------------------- delete
class AuthAdminError(Exception):
    """The Supabase Admin API call failed. Carries no secrets or response bodies."""


class AuthAdmin(Protocol):
    def is_configured(self) -> bool: ...

    async def delete_user(self, user_id: uuid.UUID) -> None: ...


class SupabaseAuthAdmin:
    """Deletes auth users through the Supabase Admin API with the service-role key."""

    def __init__(
        self,
        supabase_url: str,
        service_role_key: SecretStr,
        *,
        timeout_seconds: float = ADMIN_TIMEOUT_SECONDS,
    ) -> None:
        self._base = supabase_url.rstrip("/")
        self._key = service_role_key
        self._timeout = timeout_seconds

    def is_configured(self) -> bool:
        return bool(self._key.get_secret_value())

    async def delete_user(self, user_id: uuid.UUID) -> None:
        key = self._key.get_secret_value()
        if not key:
            raise AuthAdminError("SUPABASE_SERVICE_ROLE_KEY is not configured")
        url = f"{self._base}/auth/v1/admin/users/{user_id}"
        headers = {"apikey": key, "Authorization": f"Bearer {key}"}
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.delete(url, headers=headers)
        except httpx.HTTPError as exc:
            raise AuthAdminError(f"transport error: {type(exc).__name__}") from None
        # 404: the auth user is already gone (e.g. a retry after a partial failure).
        if resp.status_code in (200, 204, 404):
            return
        raise AuthAdminError(f"unexpected status {resp.status_code}")


class NoopAuthAdmin:
    """Test mode (``AUTH_TEST_MODE``): there is no Supabase auth user to delete."""

    def is_configured(self) -> bool:
        return True

    async def delete_user(self, user_id: uuid.UUID) -> None:
        return None


def build_auth_admin(settings: Settings) -> AuthAdmin:
    if settings.auth_test_mode:
        return NoopAuthAdmin()
    return SupabaseAuthAdmin(settings.supabase_url, settings.supabase_service_role_key)


async def delete_account(session: AsyncSession, admin: AuthAdmin, user_id: uuid.UUID) -> None:
    """Hard-delete every row for the user, tombstone the id, commit, then delete the auth user.

    - Admin API not configured: 503 ``auth_unavailable`` before any DB write.
    - Admin call fails after the commit: 502 ``account_delete_incomplete``. A retry is safe:
      DELETE /me accepts a tombstoned caller, the DB delete is a no-op, and the admin call is
      repeated (a 404 from Supabase counts as done).
    """
    if not admin.is_configured():
        log.error("account_delete_unavailable", reason="auth admin not configured")
        raise AppError(
            "auth_unavailable",
            "Account deletion is temporarily unavailable. Nothing was deleted; try again later.",
            503,
        )
    await UserRepository(session).delete(user_id)
    await session.commit()
    try:
        await admin.delete_user(user_id)
    except AuthAdminError as exc:
        log.error("account_delete_incomplete", user_id=str(user_id), reason=str(exc))
        raise AppError(
            "account_delete_incomplete",
            "Your data was deleted, but your sign-in account could not be removed. "
            "Please try again.",
            502,
        ) from None
    log.info("account_deleted", user_id=str(user_id))
