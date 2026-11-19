"""backend/scripts/mint_test_token.py: ENV=test only; tokens pass the test-mode verifier."""

from __future__ import annotations

import importlib.util
import uuid
from pathlib import Path
from types import ModuleType

import pytest

from trail.auth import StaticKeyVerifier, issuer_for
from trail.auth_test_keys import load_or_create_test_private_key
from trail.config import Settings

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "mint_test_token.py"


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("mint_test_token", SCRIPT)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("env", ["local", "prod"])
def test_refuses_outside_test_env(
    env: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    script = _load_script()
    settings = Settings(_env_file=None, env=env)
    code = script.main([str(uuid.uuid4())], settings=settings, key_path=tmp_path / "k.pem")
    assert code == 2
    out = capsys.readouterr()
    assert out.out == ""
    assert "ENV=test" in out.err
    assert not (tmp_path / "k.pem").exists()


async def test_minted_token_verifies_in_test_mode(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    script = _load_script()
    settings = Settings(_env_file=None, env="test", auth_test_mode=True)
    key_path = tmp_path / "k.pem"
    user_id = uuid.uuid4()
    assert script.main([str(user_id), "--email", "v@example.com"], settings, key_path) == 0
    token = capsys.readouterr().out.strip()

    public = load_or_create_test_private_key(key_path).public_key()
    claims = await StaticKeyVerifier(public, issuer_for(settings.supabase_url)).verify(token)
    assert claims.sub == user_id
    assert claims.email == "v@example.com"
