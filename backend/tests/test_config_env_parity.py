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
