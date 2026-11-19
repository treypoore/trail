"""Supabase JWT verification and the ``CurrentUser`` dependency (SECURITY §2).

- Bearer token only. Signature checked against Supabase's JWKS
  (``SUPABASE_URL/auth/v1/.well-known/jwks.json``), cached for 10 minutes and refetched when a
  token names an unknown ``kid`` (at most once per ``MIN_REFETCH_SECONDS``).
- Asymmetric algorithms only (RS256, ES256); the JWK's algorithm must match the token header,
  so ``HS256`` and ``none`` are always rejected.
- Required claims: ``exp``, ``sub``, ``aud == "authenticated"``,
  ``iss == SUPABASE_URL + "/auth/v1"`` and ``role == "authenticated"``.
- Test mode (``AUTH_TEST_MODE``, only with ``ENV=test``): same checks, against a test RSA key.

Every failure is a 401 with a generic message; the reason is logged, the token never is.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from trail.config import Settings
from trail.db.session import get_session
from trail.errors import AppError
from trail.logging import get_logger
from trail.services.account import AccountDeletedError, provision_user

log = get_logger("trail.auth")

ALLOWED_ALGORITHMS: frozenset[str] = frozenset({"RS256", "ES256"})
AUDIENCE = "authenticated"
REQUIRED_ROLE = "authenticated"
JWKS_TTL_SECONDS = 600.0
JWKS_STALE_GRACE_SECONDS = 3600.0
MIN_REFETCH_SECONDS = 30.0
JWKS_TIMEOUT_SECONDS = 5.0
LEEWAY_SECONDS = 10


class InvalidTokenError(Exception):
    """The token is missing, malformed, forged, expired or not for us. Maps to 401."""


class AuthUnavailableError(Exception):
    """The JWKS could not be fetched. Maps to 503 (not the client's fault)."""


@dataclass(frozen=True, slots=True)
class TokenClaims:
    sub: uuid.UUID
    email: str


@dataclass(frozen=True, slots=True)
class CurrentUser:
    id: uuid.UUID
    email: str


class TokenVerifier(Protocol):
    async def verify(self, token: str) -> TokenClaims: ...


def issuer_for(supabase_url: str) -> str:
    return supabase_url.rstrip("/") + "/auth/v1"


def _unverified_header(token: str) -> dict[str, Any]:
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise InvalidTokenError("malformed token") from exc
    alg = header.get("alg")
    if alg not in ALLOWED_ALGORITHMS:
        raise InvalidTokenError(f"algorithm not allowed: {alg!r}")
    return header


def decode_and_check(token: str, key: Any, algorithm: str, issuer: str) -> TokenClaims:
    """Verify signature + registered claims, then Supabase's role claim. Pure; unit-tested."""
    if algorithm not in ALLOWED_ALGORITHMS:
        raise InvalidTokenError(f"algorithm not allowed: {algorithm!r}")
    try:
        claims = jwt.decode(
            token,
            key,
            algorithms=[algorithm],
            audience=AUDIENCE,
            issuer=issuer,
            leeway=LEEWAY_SECONDS,
            options={"require": ["exp", "sub", "aud", "iss"]},
        )
    except jwt.PyJWTError as exc:
        raise InvalidTokenError(type(exc).__name__) from exc
    if claims.get("role") != REQUIRED_ROLE:
        raise InvalidTokenError("role is not authenticated")
    if claims.get("is_anonymous") is True:
        raise InvalidTokenError("anonymous sign-ins are not accepted")
    try:
        sub = uuid.UUID(str(claims["sub"]))
    except ValueError as exc:
        raise InvalidTokenError("sub is not a uuid") from exc
    email = claims.get("email")
    if not isinstance(email, str) or not email.strip():
        raise InvalidTokenError("missing email")
    return TokenClaims(sub=sub, email=email)


class StaticKeyVerifier:
    """Verifies RS256 tokens against one RSA public key (test mode only)."""

    def __init__(self, public_key: rsa.RSAPublicKey, issuer: str) -> None:
        self._key = public_key
        self._issuer = issuer

    async def verify(self, token: str) -> TokenClaims:
        header = _unverified_header(token)
        if header["alg"] != "RS256":
            raise InvalidTokenError("test mode accepts RS256 only")
        return decode_and_check(token, self._key, "RS256", self._issuer)


class JwksVerifier:
    """Verifies Supabase tokens against the project's JWKS.

    - Keys are cached for ``ttl_seconds`` and refetched when a token names an unknown ``kid``.
    - Fetch attempts (successful or not) are throttled to one per ``min_refetch_seconds``, so
      random kids or an outage cannot hammer the endpoint.
    - If a TTL refresh fails, keys fetched within ``stale_grace_seconds`` keep being served.
      An unknown kid during an outage is a 503 (it cannot be verified), never a silent 401.
    - Fetches are serialized with an ``asyncio.Lock`` (re-created per event loop, since a Lambda
      container may run successive invocations on different loops).
    """

    def __init__(
        self,
        supabase_url: str,
        *,
        ttl_seconds: float = JWKS_TTL_SECONDS,
        min_refetch_seconds: float = MIN_REFETCH_SECONDS,
        stale_grace_seconds: float = JWKS_STALE_GRACE_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._issuer = issuer_for(supabase_url)
        self.jwks_url = self._issuer + "/.well-known/jwks.json"
        self._ttl = ttl_seconds
        self._min_refetch = min_refetch_seconds
        self._grace = stale_grace_seconds
        self._clock = clock
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched_at: float | None = None
        self._last_attempt_at: float | None = None
        self._lock_obj: asyncio.Lock | None = None
        self._lock_loop: asyncio.AbstractEventLoop | None = None

    def _lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if self._lock_obj is None or self._lock_loop is not loop:
            self._lock_obj = asyncio.Lock()
            self._lock_loop = loop
        return self._lock_obj

    async def _fetch(self) -> None:
        try:
            async with httpx.AsyncClient(timeout=JWKS_TIMEOUT_SECONDS) as client:
                resp = await client.get(self.jwks_url)
            resp.raise_for_status()
            data = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("jwks_fetch_failed", exc_type=type(exc).__name__)
            raise AuthUnavailableError("could not fetch JWKS") from exc

        keys: dict[str, jwt.PyJWK] = {}
        for raw in data.get("keys", []) if isinstance(data, dict) else []:
            kid = raw.get("kid") if isinstance(raw, dict) else None
            if not kid:
                continue
            try:
                jwk = jwt.PyJWK(raw)
            except jwt.PyJWTError:
                continue  # unsupported key type (e.g. a symmetric "oct" key): never usable
            if jwk.algorithm_name in ALLOWED_ALGORITHMS:
                keys[kid] = jwk
        self._keys = keys
        self._fetched_at = self._clock()
        log.info("jwks_fetched", key_count=len(keys))

    def _age(self) -> float | None:
        return None if self._fetched_at is None else self._clock() - self._fetched_at

    def _is_stale(self) -> bool:
        age = self._age()
        return age is None or age >= self._ttl

    def _within_grace(self) -> bool:
        age = self._age()
        return age is not None and age < self._grace

    def _may_attempt(self) -> bool:
        return (
            self._last_attempt_at is None
            or self._clock() - self._last_attempt_at >= self._min_refetch
        )

    async def _refresh_if_stale(self) -> None:
        if not self._is_stale():
            return
        # Decide under the lock, so coroutines arriving mid-fetch wait for its result instead of
        # seeing the throttle and failing.
        async with self._lock():
            if not self._is_stale():
                return  # refreshed by another coroutine while this one waited
            if self._may_attempt():
                self._last_attempt_at = self._clock()
                try:
                    await self._fetch()
                    return
                except AuthUnavailableError:
                    if not self._within_grace():
                        raise
            if self._within_grace():
                log.warning("jwks_serving_stale_keys", age_s=round(self._age() or 0.0))
                return
            raise AuthUnavailableError("JWKS unavailable")

    async def _refetch_for_unknown_kid(self, kid: str) -> None:
        async with self._lock():
            if kid in self._keys or not self._may_attempt():
                return
            self._last_attempt_at = self._clock()
            await self._fetch()  # failure -> AuthUnavailableError (503): cannot verify this kid

    async def _key_for(self, kid: str) -> jwt.PyJWK | None:
        await self._refresh_if_stale()
        if kid not in self._keys:
            await self._refetch_for_unknown_kid(kid)
        return self._keys.get(kid)

    async def verify(self, token: str) -> TokenClaims:
        header = _unverified_header(token)
        kid = header.get("kid")
        if not isinstance(kid, str) or not kid:
            raise InvalidTokenError("missing kid")
        jwk = await self._key_for(kid)
        if jwk is None:
            raise InvalidTokenError("unknown kid")
        if jwk.algorithm_name != header["alg"]:
            raise InvalidTokenError("algorithm does not match key")
        return decode_and_check(token, jwk.key, jwk.algorithm_name, self._issuer)


def build_token_verifier(settings: Settings) -> TokenVerifier:
    if settings.auth_test_mode:
        if settings.env != "test":  # belt and braces; Settings and create_app also refuse this
            raise RuntimeError("AUTH_TEST_MODE is only allowed when ENV=test")
        from trail.auth_test_keys import load_or_create_test_private_key

        public_key = load_or_create_test_private_key().public_key()
        return StaticKeyVerifier(public_key, issuer_for(settings.supabase_url))
    return JwksVerifier(settings.supabase_url)


def get_token_verifier(request: Request) -> TokenVerifier:
    state = request.app.state
    verifier: TokenVerifier | None = getattr(state, "token_verifier", None)
    if verifier is None:
        verifier = build_token_verifier(state.settings)
        state.token_verifier = verifier
    return verifier


_bearer = HTTPBearer(auto_error=False)


def _unauthorized(message: str = "Missing or invalid access token") -> HTTPException:
    return HTTPException(status_code=401, detail=message, headers={"WWW-Authenticate": "Bearer"})


async def get_verified_claims(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    verifier: TokenVerifier = Depends(get_token_verifier),
) -> TokenClaims:
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise _unauthorized()
    try:
        return await verifier.verify(credentials.credentials)
    except InvalidTokenError as exc:
        log.info("auth_rejected", reason=str(exc))
        raise _unauthorized() from exc
    except AuthUnavailableError as exc:
        raise AppError(
            "auth_unavailable", "Sign-in could not be verified. Try again shortly.", 503
        ) from exc


async def get_current_user(
    claims: TokenClaims = Depends(get_verified_claims),
    session: AsyncSession = Depends(get_session),
) -> CurrentUser:
    """The verified caller. JIT-provisions ``app.users`` on first sight.

    A deleted (tombstoned) account gets 401 and is not re-created, even with a token that is
    still within its lifetime.
    """
    try:
        await provision_user(session, claims.sub, claims.email)
    except AccountDeletedError as exc:
        log.info("auth_rejected", reason="account deleted")
        raise _unauthorized("This account has been deleted") from exc
    return CurrentUser(id=claims.sub, email=claims.email)
