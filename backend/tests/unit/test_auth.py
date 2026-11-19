"""SECURITY §2: token verification (test-key verifier and the Supabase JWKS verifier)."""

from __future__ import annotations

import asyncio
import base64
import datetime as dt
import json
import uuid
from pathlib import Path
from typing import Any

import httpx
import jwt
import pytest
import respx
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from jwt.algorithms import ECAlgorithm, RSAAlgorithm

from trail.auth import (
    AuthUnavailableError,
    InvalidTokenError,
    JwksVerifier,
    StaticKeyVerifier,
    build_token_verifier,
    decode_and_check,
    issuer_for,
)
from trail.auth_test_keys import load_or_create_test_private_key
from trail.config import Settings

SUPABASE_URL = "https://proj-ref.supabase.co"
ISSUER = SUPABASE_URL + "/auth/v1"
JWKS_URL = ISSUER + "/.well-known/jwks.json"


def _b64(data: dict[str, Any]) -> str:
    raw = json.dumps(data, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _claims(**overrides: Any) -> dict[str, Any]:
    now = dt.datetime.now(dt.UTC)
    claims: dict[str, Any] = {
        "sub": str(uuid.uuid4()),
        "email": "u@example.com",
        "aud": "authenticated",
        "iss": ISSUER,
        "role": "authenticated",
        "iat": now,
        "exp": now + dt.timedelta(hours=1),
    }
    claims.update(overrides)
    return {k: v for k, v in claims.items() if v is not None}


@pytest.fixture(scope="module")
def rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="module")
def ec_key() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


def _sign(key: Any, alg: str = "RS256", kid: str = "k1", **claims: Any) -> str:
    return jwt.encode(_claims(**claims), key, algorithm=alg, headers={"kid": kid})


# ----------------------------------------------------------------- decode_and_check (pure)
def test_valid_token_returns_claims(rsa_key: rsa.RSAPrivateKey) -> None:
    sub = uuid.uuid4()
    out = decode_and_check(_sign(rsa_key, sub=str(sub)), rsa_key.public_key(), "RS256", ISSUER)
    assert out.sub == sub
    assert out.email == "u@example.com"


def test_is_anonymous_false_is_accepted(rsa_key: rsa.RSAPrivateKey) -> None:
    token = jwt.encode(_claims(is_anonymous=False), rsa_key, algorithm="RS256")
    assert decode_and_check(token, rsa_key.public_key(), "RS256", ISSUER).email


@pytest.mark.parametrize(
    ("overrides", "label"),
    [
        ({"exp": dt.datetime.now(dt.UTC) - dt.timedelta(minutes=5)}, "expired"),
        ({"aud": "anon"}, "wrong audience"),
        ({"aud": None}, "missing audience"),
        ({"iss": "https://evil.example/auth/v1"}, "wrong issuer"),
        ({"iss": None}, "missing issuer"),
        ({"role": "anon"}, "anon role"),
        ({"role": "service_role"}, "service role"),
        ({"role": None}, "missing role"),
        ({"exp": None}, "missing exp"),
        ({"sub": "not-a-uuid"}, "sub not uuid"),
        ({"sub": None}, "missing sub"),
        ({"is_anonymous": True}, "anonymous sign-in"),
        ({"email": None}, "missing email"),
        ({"email": ""}, "empty email"),
        ({"email": "   "}, "blank email"),
        ({"email": 42}, "non-string email"),
    ],
)
def test_bad_claims_rejected(
    rsa_key: rsa.RSAPrivateKey, overrides: dict[str, Any], label: str
) -> None:
    token = jwt.encode(_claims(**overrides), rsa_key, algorithm="RS256")
    with pytest.raises(InvalidTokenError):
        decode_and_check(token, rsa_key.public_key(), "RS256", ISSUER)


def test_wrong_key_rejected(rsa_key: rsa.RSAPrivateKey) -> None:
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(InvalidTokenError):
        decode_and_check(_sign(other), rsa_key.public_key(), "RS256", ISSUER)


def test_symmetric_algorithm_never_allowed(rsa_key: rsa.RSAPrivateKey) -> None:
    with pytest.raises(InvalidTokenError):
        decode_and_check("x.y.z", rsa_key.public_key(), "HS256", ISSUER)


def test_issuer_for_strips_trailing_slash() -> None:
    assert issuer_for(SUPABASE_URL + "/") == ISSUER


# ------------------------------------------------------------------- StaticKeyVerifier
@pytest.fixture
def static_verifier(rsa_key: rsa.RSAPrivateKey) -> StaticKeyVerifier:
    return StaticKeyVerifier(rsa_key.public_key(), ISSUER)


async def test_static_verifier_accepts_valid(
    static_verifier: StaticKeyVerifier, rsa_key: rsa.RSAPrivateKey
) -> None:
    sub = uuid.uuid4()
    assert (await static_verifier.verify(_sign(rsa_key, sub=str(sub)))).sub == sub


async def test_static_verifier_rejects_hs256(static_verifier: StaticKeyVerifier) -> None:
    token = jwt.encode(_claims(), "shared-secret-that-is-long-enough-32b", algorithm="HS256")
    with pytest.raises(InvalidTokenError, match="algorithm"):
        await static_verifier.verify(token)


async def test_static_verifier_rejects_alg_none(static_verifier: StaticKeyVerifier) -> None:
    payload = _claims(iat=None, exp=int(dt.datetime.now(dt.UTC).timestamp()) + 3600)
    token = f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64(payload)}."
    with pytest.raises(InvalidTokenError):
        await static_verifier.verify(token)


async def test_static_verifier_rejects_garbage(static_verifier: StaticKeyVerifier) -> None:
    with pytest.raises(InvalidTokenError):
        await static_verifier.verify("not-a-jwt")


async def test_static_verifier_rejects_tampered_payload(
    static_verifier: StaticKeyVerifier, rsa_key: rsa.RSAPrivateKey
) -> None:
    header, _payload, signature = _sign(rsa_key).split(".")
    now = int(dt.datetime.now(dt.UTC).timestamp())
    forged = _b64(_claims(sub=str(uuid.uuid4()), iat=now, exp=now + 3600))
    with pytest.raises(InvalidTokenError):
        await static_verifier.verify(f"{header}.{forged}.{signature}")


# ------------------------------------------------------------------------- JwksVerifier
def _jwk(public_key: Any, kid: str, alg: str) -> dict[str, Any]:
    algo = RSAAlgorithm if alg == "RS256" else ECAlgorithm
    data: dict[str, Any] = json.loads(algo.to_jwk(public_key))
    data.update({"kid": kid, "alg": alg, "use": "sig"})
    return data


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def jwks_body(rsa_key: rsa.RSAPrivateKey, ec_key: ec.EllipticCurvePrivateKey) -> dict[str, Any]:
    return {
        "keys": [
            _jwk(rsa_key.public_key(), "rsa-1", "RS256"),
            _jwk(ec_key.public_key(), "ec-1", "ES256"),
            # A symmetric key must never become usable.
            {"kty": "oct", "kid": "hs-1", "k": "c2VjcmV0", "alg": "HS256"},
        ]
    }


@respx.mock
async def test_jwks_accepts_rs256_and_es256(
    jwks_body: dict[str, Any], rsa_key: rsa.RSAPrivateKey, ec_key: ec.EllipticCurvePrivateKey
) -> None:
    route = respx.get(JWKS_URL).mock(return_value=httpx.Response(200, json=jwks_body))
    verifier = JwksVerifier(SUPABASE_URL)
    sub = uuid.uuid4()
    assert (await verifier.verify(_sign(rsa_key, "RS256", "rsa-1", sub=str(sub)))).sub == sub
    assert (await verifier.verify(_sign(ec_key, "ES256", "ec-1", sub=str(sub)))).sub == sub
    assert route.call_count == 1  # cached between calls


@respx.mock
async def test_jwks_rejects_hs256_signed_with_oct_key(jwks_body: dict[str, Any]) -> None:
    respx.get(JWKS_URL).mock(return_value=httpx.Response(200, json=jwks_body))
    secret = "an-hmac-secret-that-is-at-least-32-bytes"
    token = jwt.encode(_claims(), secret, algorithm="HS256", headers={"kid": "hs-1"})
    with pytest.raises(InvalidTokenError):
        await JwksVerifier(SUPABASE_URL).verify(token)


@respx.mock
async def test_jwks_rejects_alg_mismatch_with_key(
    jwks_body: dict[str, Any], ec_key: ec.EllipticCurvePrivateKey
) -> None:
    respx.get(JWKS_URL).mock(return_value=httpx.Response(200, json=jwks_body))
    token = _sign(ec_key, "ES256", "rsa-1")  # claims to be the RSA key
    with pytest.raises(InvalidTokenError, match="algorithm does not match"):
        await JwksVerifier(SUPABASE_URL).verify(token)


@respx.mock
async def test_jwks_rejects_missing_kid(rsa_key: rsa.RSAPrivateKey) -> None:
    token = jwt.encode(_claims(), rsa_key, algorithm="RS256")
    with pytest.raises(InvalidTokenError, match="kid"):
        await JwksVerifier(SUPABASE_URL).verify(token)


@respx.mock
async def test_jwks_refetches_on_unknown_kid(
    rsa_key: rsa.RSAPrivateKey, jwks_body: dict[str, Any]
) -> None:
    rotated = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    rotated_body = {"keys": [*jwks_body["keys"], _jwk(rotated.public_key(), "rsa-2", "RS256")]}
    route = respx.get(JWKS_URL).mock(
        side_effect=[httpx.Response(200, json=jwks_body), httpx.Response(200, json=rotated_body)]
    )
    clock = FakeClock()
    verifier = JwksVerifier(SUPABASE_URL, clock=clock)
    await verifier.verify(_sign(rsa_key, kid="rsa-1"))
    clock.now += 60  # past the min refetch interval, within the TTL
    await verifier.verify(_sign(rotated, kid="rsa-2"))
    assert route.call_count == 2


@respx.mock
async def test_jwks_unknown_kid_refetch_is_throttled(
    rsa_key: rsa.RSAPrivateKey, jwks_body: dict[str, Any]
) -> None:
    route = respx.get(JWKS_URL).mock(return_value=httpx.Response(200, json=jwks_body))
    clock = FakeClock()
    verifier = JwksVerifier(SUPABASE_URL, clock=clock)
    await verifier.verify(_sign(rsa_key, kid="rsa-1"))
    for _ in range(5):
        with pytest.raises(InvalidTokenError, match="unknown kid"):
            await verifier.verify(_sign(rsa_key, kid="nope"))
    assert route.call_count == 1  # random kids cannot hammer the JWKS endpoint


@respx.mock
async def test_jwks_cache_expires_after_ttl(
    rsa_key: rsa.RSAPrivateKey, jwks_body: dict[str, Any]
) -> None:
    route = respx.get(JWKS_URL).mock(return_value=httpx.Response(200, json=jwks_body))
    clock = FakeClock()
    verifier = JwksVerifier(SUPABASE_URL, clock=clock)
    await verifier.verify(_sign(rsa_key, kid="rsa-1"))
    clock.now += 599
    await verifier.verify(_sign(rsa_key, kid="rsa-1"))
    assert route.call_count == 1
    clock.now += 2
    await verifier.verify(_sign(rsa_key, kid="rsa-1"))
    assert route.call_count == 2


@respx.mock
@pytest.mark.parametrize(
    "response",
    [httpx.Response(500), httpx.Response(200, content=b"not json")],
)
async def test_jwks_fetch_failure_is_unavailable(
    rsa_key: rsa.RSAPrivateKey, response: httpx.Response
) -> None:
    respx.get(JWKS_URL).mock(return_value=response)
    with pytest.raises(AuthUnavailableError):
        await JwksVerifier(SUPABASE_URL).verify(_sign(rsa_key, kid="rsa-1"))


@respx.mock
async def test_jwks_network_error_is_unavailable(rsa_key: rsa.RSAPrivateKey) -> None:
    respx.get(JWKS_URL).mock(side_effect=httpx.ConnectError("boom"))
    with pytest.raises(AuthUnavailableError):
        await JwksVerifier(SUPABASE_URL).verify(_sign(rsa_key, kid="rsa-1"))


@respx.mock
async def test_jwks_rejects_bad_issuer_even_with_valid_signature(
    rsa_key: rsa.RSAPrivateKey, jwks_body: dict[str, Any]
) -> None:
    respx.get(JWKS_URL).mock(return_value=httpx.Response(200, json=jwks_body))
    token = _sign(rsa_key, kid="rsa-1", iss="https://other-ref.supabase.co/auth/v1")
    with pytest.raises(InvalidTokenError):
        await JwksVerifier(SUPABASE_URL).verify(token)


# ------------------------------------------------------------------------ verifier factory
def test_build_verifier_uses_jwks_outside_test_mode() -> None:
    s = Settings(_env_file=None, env="prod", supabase_url=SUPABASE_URL)
    verifier = build_token_verifier(s)
    assert isinstance(verifier, JwksVerifier)
    assert verifier.jwks_url == JWKS_URL


def test_build_verifier_refuses_test_mode_outside_test_env() -> None:
    unsafe = Settings.model_construct(env="local", auth_test_mode=True, supabase_url=SUPABASE_URL)
    with pytest.raises(RuntimeError, match="AUTH_TEST_MODE"):
        build_token_verifier(unsafe)


def test_test_key_file_is_created_once_with_private_mode(tmp_path: Path) -> None:
    path = tmp_path / "keys" / "k.pem"
    first = load_or_create_test_private_key(path)
    assert path.stat().st_mode & 0o777 == 0o600
    second = load_or_create_test_private_key(path)
    assert first.private_numbers() == second.private_numbers()


# ------------------------------------------------------------- JWKS outage / concurrency
@respx.mock
async def test_jwks_serves_stale_keys_within_grace_when_refetch_fails(
    rsa_key: rsa.RSAPrivateKey, jwks_body: dict[str, Any]
) -> None:
    route = respx.get(JWKS_URL).mock(
        side_effect=[httpx.Response(200, json=jwks_body), httpx.Response(503)]
    )
    clock = FakeClock()
    verifier = JwksVerifier(SUPABASE_URL, clock=clock)
    await verifier.verify(_sign(rsa_key, kid="rsa-1"))
    clock.now += 601  # TTL expired, refetch fails, keys are 10 min old (< 1 h grace)
    assert (await verifier.verify(_sign(rsa_key, kid="rsa-1"))).email
    assert route.call_count == 2
    clock.now += 5  # within the retry throttle: no new attempt, stale keys still served
    await verifier.verify(_sign(rsa_key, kid="rsa-1"))
    assert route.call_count == 2


@respx.mock
async def test_jwks_stale_keys_expire_after_grace(
    rsa_key: rsa.RSAPrivateKey, jwks_body: dict[str, Any]
) -> None:
    respx.get(JWKS_URL).mock(side_effect=[httpx.Response(200, json=jwks_body), httpx.Response(503)])
    clock = FakeClock()
    verifier = JwksVerifier(SUPABASE_URL, clock=clock)
    await verifier.verify(_sign(rsa_key, kid="rsa-1"))
    clock.now += 3601
    with pytest.raises(AuthUnavailableError):
        await verifier.verify(_sign(rsa_key, kid="rsa-1"))


@respx.mock
async def test_jwks_unknown_kid_during_outage_is_unavailable(
    rsa_key: rsa.RSAPrivateKey, jwks_body: dict[str, Any]
) -> None:
    respx.get(JWKS_URL).mock(side_effect=[httpx.Response(200, json=jwks_body), httpx.Response(503)])
    clock = FakeClock()
    verifier = JwksVerifier(SUPABASE_URL, clock=clock)
    await verifier.verify(_sign(rsa_key, kid="rsa-1"))
    clock.now += 60
    with pytest.raises(AuthUnavailableError):
        await verifier.verify(_sign(rsa_key, kid="rotated-kid"))


@respx.mock
async def test_jwks_concurrent_cold_start_fetches_once(
    rsa_key: rsa.RSAPrivateKey, jwks_body: dict[str, Any]
) -> None:
    async def slow_jwks(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.05)
        return httpx.Response(200, json=jwks_body)

    route = respx.get(JWKS_URL).mock(side_effect=slow_jwks)
    verifier = JwksVerifier(SUPABASE_URL)
    tokens = [_sign(rsa_key, kid="rsa-1") for _ in range(10)]
    results = await asyncio.gather(*(verifier.verify(t) for t in tokens))
    assert len(results) == 10
    assert route.call_count == 1
