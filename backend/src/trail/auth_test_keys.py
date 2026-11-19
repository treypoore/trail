"""Test-mode JWT signing key (``AUTH_TEST_MODE``, ``ENV=test`` only).

A locally started test-mode API and ``scripts/mint_test_token.py`` share one RSA key stored at a
git-ignored path. Whichever runs first creates it (mode 0600). The pytest suite does not use this
file: ``conftest.py`` injects an in-memory key.
"""

from __future__ import annotations

import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from trail.config import REPO_ROOT

TEST_KEY_PATH = REPO_ROOT / "backend" / ".test-keys" / "jwt_test_rsa.pem"
TEST_KEY_ID = "trail-test-key"


def generate_test_private_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def load_or_create_test_private_key(path: Path = TEST_KEY_PATH) -> rsa.RSAPrivateKey:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        key = generate_test_private_key()
        pem = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        # O_EXCL: if another process created it in the meantime, use theirs instead.
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "wb") as fh:
                fh.write(pem)
            return key
    loaded = serialization.load_pem_private_key(path.read_bytes(), password=None)
    if not isinstance(loaded, rsa.RSAPrivateKey):
        raise ValueError(f"{path} is not an RSA private key")
    return loaded
