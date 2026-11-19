"""Print a test-mode JWT for a user id (for curl checks against a local test-mode API).

Usage (from backend/):
    ENV=test PYTHONPATH=src uv run --no-sync python scripts/mint_test_token.py <user-uuid> \\
        [--email you@example.com] [--ttl-minutes 60]

Refuses to run unless the settings say ``ENV=test``. Signs with the shared test key at
``backend/.test-keys/jwt_test_rsa.pem`` (git-ignored; created on first use), which a test-mode API
(``ENV=test AUTH_TEST_MODE=true``) verifies against. Issuer is ``SUPABASE_URL + /auth/v1`` from
the same settings, so start the API with the same environment.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
import uuid
from collections.abc import Sequence
from pathlib import Path

import jwt

from trail.auth import AUDIENCE, REQUIRED_ROLE, issuer_for
from trail.auth_test_keys import TEST_KEY_ID, TEST_KEY_PATH, load_or_create_test_private_key
from trail.config import Settings, get_settings


def mint(
    settings: Settings,
    user_id: uuid.UUID,
    email: str,
    ttl: dt.timedelta,
    key_path: Path = TEST_KEY_PATH,
) -> str:
    if settings.env != "test":
        raise PermissionError("mint_test_token refuses to run unless ENV=test")
    key = load_or_create_test_private_key(key_path)
    now = dt.datetime.now(dt.UTC)
    claims = {
        "sub": str(user_id),
        "email": email,
        "aud": AUDIENCE,
        "role": REQUIRED_ROLE,
        "iss": issuer_for(settings.supabase_url),
        "iat": now,
        "exp": now + ttl,
    }
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": TEST_KEY_ID})


def main(
    argv: Sequence[str] | None = None,
    settings: Settings | None = None,
    key_path: Path = TEST_KEY_PATH,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("user_id", type=uuid.UUID)
    parser.add_argument("--email", default="test-user@example.com")
    parser.add_argument("--ttl-minutes", type=int, default=60)
    args = parser.parse_args(argv)

    settings = settings or get_settings()
    try:
        token = mint(
            settings, args.user_id, args.email, dt.timedelta(minutes=args.ttl_minutes), key_path
        )
    except PermissionError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
