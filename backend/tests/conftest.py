"""Shared test fixtures.

- Never reads the repo-root ``.env``: settings are built with ``_env_file=None``.
- Database tests use Docker Postgres ``trail_test`` (``TEST_DATABASE_URL``). The ``app`` schema is
  dropped and re-migrated to head once per session; each test then runs inside one outer
  transaction that is rolled back (services' ``commit()`` only releases a SAVEPOINT).
- Auth uses an in-memory RSA key: ``make_token`` signs, the app's verifier checks.
"""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

import trail.main
import trail.worker.local
from trail.auth import StaticKeyVerifier, issuer_for
from trail.auth_test_keys import TEST_KEY_ID, generate_test_private_key
from trail.config import Settings, get_settings
from trail.db.repositories.users import UserRepository
from trail.db.session import SessionFactory, get_session_factory, install_search_path
from trail.main import create_app
from trail.services.account import NoopAuthAdmin

from .db_utils import reset_and_migrate
from .fakes import FakeEmbeddingProvider, FakeLLMProvider


# ------------------------------------------------------------------------------------ settings
def _test_settings() -> Settings:
    # _env_file=None: never depend on (or read) a developer's repo-root .env in tests.
    base = Settings(_env_file=None, env="test", auth_test_mode=True)
    return Settings(
        _env_file=None,
        env="test",
        auth_test_mode=True,
        cors_origins="http://localhost:5173",
        # The app under test must never touch the dev database.
        database_url=base.test_database_url,
    )


@pytest.fixture(autouse=True)
def _no_real_env_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any code path that falls back to get_settings() gets .env-free test settings."""
    get_settings.cache_clear()
    monkeypatch.setattr(trail.main, "get_settings", _test_settings)
    monkeypatch.setattr(trail.worker.local, "get_settings", _test_settings)


@pytest.fixture
def settings() -> Settings:
    return _test_settings()


# ------------------------------------------------------------------------------------ database
@pytest.fixture(scope="session")
def test_database_url() -> str:
    return _test_settings().test_database_url


@pytest.fixture(scope="session")
def migrated_db(test_database_url: str) -> str:
    """Session-wide: a fresh schema at Alembic head. Returns the database URL."""
    try:
        reset_and_migrate(test_database_url)
    except OSError as exc:  # connection refused etc.
        pytest.fail(f"test database unreachable ({exc!r}); run `make db-up` first")
    return test_database_url


@pytest.fixture
async def db_engine(migrated_db: str) -> AsyncIterator[AsyncEngine]:
    engine = install_search_path(create_async_engine(migrated_db, poolclass=NullPool))
    yield engine
    await engine.dispose()


@pytest.fixture
async def db_session(db_engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """A session inside one outer transaction that is always rolled back.

    ``join_transaction_mode="create_savepoint"`` turns the code's ``commit()`` calls into
    SAVEPOINT releases, so nothing a test writes survives it.
    """
    async with db_engine.connect() as conn:
        outer = await conn.begin()
        session = AsyncSession(
            bind=conn,
            expire_on_commit=False,
            autoflush=False,
            join_transaction_mode="create_savepoint",
        )
        try:
            yield session
        finally:
            await session.close()
            if outer.is_active:
                await outer.rollback()


@pytest.fixture
def session_factory(db_session: AsyncSession) -> SessionFactory:
    """A SessionFactory that always hands out the per-test session (and never closes it)."""

    @asynccontextmanager
    async def _factory() -> AsyncIterator[AsyncSession]:
        yield db_session

    return _factory


# ---------------------------------------------------------------------------------------- auth
@pytest.fixture(scope="session")
def test_private_key() -> rsa.RSAPrivateKey:
    return generate_test_private_key()


@pytest.fixture
def make_token(test_private_key: rsa.RSAPrivateKey, settings: Settings) -> Callable[..., str]:
    """JWT factory. Defaults produce a valid Supabase-shaped access token for test mode."""
    default_issuer = issuer_for(settings.supabase_url)

    def _make(
        sub: uuid.UUID | str,
        email: str | None = "user@example.com",
        *,
        exp: dt.timedelta | dt.datetime = dt.timedelta(hours=1),
        tamper: bool = False,
        aud: str | None = "authenticated",
        iss: str | None = default_issuer,
        role: str | None = "authenticated",
        algorithm: str = "RS256",
        key: Any = None,
        extra: dict[str, Any] | None = None,
    ) -> str:
        now = dt.datetime.now(dt.UTC)
        expires = exp if isinstance(exp, dt.datetime) else now + exp
        claims: dict[str, Any] = {"sub": str(sub), "iat": now, "exp": expires}
        for name, value in (("email", email), ("aud", aud), ("iss", iss), ("role", role)):
            if value is not None:
                claims[name] = value
        claims.update(extra or {})
        signing_key = key if key is not None else test_private_key
        token = jwt.encode(claims, signing_key, algorithm=algorithm, headers={"kid": TEST_KEY_ID})
        if tamper:
            header, payload, signature = token.split(".")
            # Flip one signature character: same shape, wrong signature.
            swapped = "A" if signature[-2] != "A" else "B"
            token = f"{header}.{payload}.{signature[:-2]}{swapped}{signature[-1]}"
        return token

    return _make


@dataclass(frozen=True)
class TestUser:
    __test__ = False  # not a pytest test class

    id: uuid.UUID
    email: str
    token: str

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _provision(session: AsyncSession, make: Callable[..., str], email: str) -> TestUser:
    user_id = uuid.uuid4()
    await UserRepository(session).upsert(user_id, email)
    await session.flush()
    return TestUser(id=user_id, email=email, token=make(user_id, email))


@pytest.fixture
async def user_a(db_session: AsyncSession, make_token: Callable[..., str]) -> TestUser:
    return await _provision(db_session, make_token, "alice@example.com")


@pytest.fixture
async def user_b(db_session: AsyncSession, make_token: Callable[..., str]) -> TestUser:
    return await _provision(db_session, make_token, "bob@example.com")


# ----------------------------------------------------------------------------------------- app
def _wire_test_auth(app: FastAPI, private_key: rsa.RSAPrivateKey, settings: Settings) -> None:
    app.state.token_verifier = StaticKeyVerifier(
        private_key.public_key(), issuer_for(settings.supabase_url)
    )
    app.state.auth_admin = NoopAuthAdmin()


@pytest.fixture
def app(settings: Settings, test_private_key: rsa.RSAPrivateKey) -> FastAPI:
    """App with test auth wired in. No DB override: use ``api_app``/``api_client`` for DB."""
    application = create_app(settings)
    _wire_test_auth(application, test_private_key, settings)
    return application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


@pytest.fixture
def api_app(app: FastAPI, session_factory: SessionFactory) -> FastAPI:
    """App whose DB access goes through the per-test rolled-back session."""
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    return app


@pytest.fixture
async def api_client(api_app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=api_app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


# ----------------------------------------------------------------------------------- AI fakes
@pytest.fixture
def fake_llm() -> FakeLLMProvider:
    return FakeLLMProvider()


@pytest.fixture
def fake_embedder(settings: Settings) -> FakeEmbeddingProvider:
    return FakeEmbeddingProvider(dim=settings.embedding_dim)
