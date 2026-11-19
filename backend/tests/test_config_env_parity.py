"""AC0.5: .env.example and config.Settings declare exactly the same variables."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from trail.config import Settings

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_EXAMPLE = REPO_ROOT / ".env.example"
FRONTEND_SRC = REPO_ROOT / "frontend" / "src"
_KEY = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")
_FRONTEND_EXTS = {".ts", ".tsx", ".js", ".jsx", ".mts", ".cts"}


def _example_names() -> set[str]:
    names: set[str] = set()
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("#"):
            continue
        m = _KEY.match(line)
        if m:
            names.add(m.group(1))
    return names


def test_env_example_matches_settings() -> None:
    names = _example_names()
    backend_names = {n for n in names if not n.startswith("VITE_")}
    declared = {f.upper() for f in Settings.model_fields}
    assert backend_names - declared == set(), "in .env.example but not in config.py"
    assert declared - backend_names == set(), "in config.py but not in .env.example"


def test_vite_names_used_in_frontend() -> None:
    vite_names = {n for n in _example_names() if n.startswith("VITE_")}
    if not FRONTEND_SRC.is_dir():
        pytest.skip("frontend/src does not exist yet")
    corpus = "\n".join(
        p.read_text(encoding="utf-8", errors="ignore")
        for p in FRONTEND_SRC.rglob("*")
        if p.is_file() and p.suffix in _FRONTEND_EXTS
    )
    missing = sorted(n for n in vite_names if n not in corpus)
    assert missing == [], f"VITE_ variables not referenced under frontend/src: {missing}"


_VITE_REF = re.compile(r"\bVITE_[A-Z0-9_]+\b")
_BACKEND_SRC = REPO_ROOT / "backend" / "src"
_DIRECT_ENV_READ = re.compile(r"\bos\.(?:environ|getenv)\b|\bgetenv\(")
_INLINE_COMMENT = re.compile(r"\s+#.*$")


def test_every_vite_name_read_by_frontend_is_in_env_example() -> None:
    """Reverse direction for the frontend: no VITE_ variable is read without being documented."""
    if not FRONTEND_SRC.is_dir():
        pytest.skip("frontend/src does not exist yet")
    files = [p for p in FRONTEND_SRC.rglob("*") if p.is_file() and p.suffix in _FRONTEND_EXTS]
    files += [REPO_ROOT / "frontend" / "vite.config.ts"]
    used = {
        m.group(0)
        for p in files
        if p.is_file()
        for m in _VITE_REF.finditer(p.read_text(encoding="utf-8", errors="ignore"))
    }
    undocumented = sorted(used - _example_names())
    assert undocumented == [], f"VITE_ variables read but missing from .env.example: {undocumented}"


def test_backend_reads_env_only_through_settings() -> None:
    """config.py is the single reader of the environment, so parity with Settings is complete."""
    offenders = [
        f"{p.relative_to(REPO_ROOT)}:{i}"
        for p in _BACKEND_SRC.rglob("*.py")
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if _DIRECT_ENV_READ.search(line)
    ]
    assert offenders == [], f"direct environment reads bypass Settings: {offenders}"


def _example_values() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("#"):
            continue
        m = _KEY.match(line)
        if m and not m.group(1).startswith("VITE_"):
            raw = line[m.end() :]
            values[m.group(1)] = _INLINE_COMMENT.sub("", raw).strip()
    return values


def test_settings_defaults_match_env_example_values(monkeypatch: pytest.MonkeyPatch) -> None:
    """A clean clone with no .env must behave exactly as .env.example documents."""
    values = _example_values()
    for name in values:
        monkeypatch.delenv(name, raising=False)
    defaults = Settings(_env_file=None)
    from_example = Settings(_env_file=None, **{k.lower(): v for k, v in values.items()})
    # SecretStr fields compare by secret value in pydantic v2, so this covers them too.
    assert defaults.model_dump() == from_example.model_dump()
