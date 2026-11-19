"""AC0.4: no real env file is ever tracked by git (only .env.example)."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
# Any path segment named .env or .env.<suffix> (frontend/.env.local counts too), except *.example.
_ENV_FILE = re.compile(r"(?:^|/)\.env(?:$|\.)")


def _tracked_files() -> list[str]:
    if shutil.which("git") is None or not (REPO_ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=REPO_ROOT, capture_output=True, check=True
    ).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def test_no_env_file_is_tracked() -> None:
    tracked = [p for p in _tracked_files() if _ENV_FILE.search(p) and not p.endswith(".example")]
    assert tracked == [], f"env files must never be committed: {tracked}"


def test_env_example_is_tracked() -> None:
    assert ".env.example" in _tracked_files()


@pytest.mark.parametrize("path", [".env", ".env.local", "frontend/.env.local", "backend/.env"])
def test_gitignore_covers_env_files(path: str) -> None:
    if shutil.which("git") is None or not (REPO_ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    res = subprocess.run(
        ["git", "check-ignore", "-q", "--no-index", path], cwd=REPO_ROOT, check=False
    )
    assert res.returncode == 0, f"{path} is not git-ignored"


def test_gitignore_does_not_ignore_env_example() -> None:
    if shutil.which("git") is None or not (REPO_ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    res = subprocess.run(
        ["git", "check-ignore", "-q", "--no-index", ".env.example"], cwd=REPO_ROOT, check=False
    )
    assert res.returncode == 1, ".env.example must stay tracked"


def test_test_mode_signing_key_is_git_ignored() -> None:
    if shutil.which("git") is None or not (REPO_ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    path = "backend/.test-keys/jwt_test_rsa.pem"
    res = subprocess.run(
        ["git", "check-ignore", "-q", "--no-index", path], cwd=REPO_ROOT, check=False
    )
    assert res.returncode == 0, f"{path} must be git-ignored"
