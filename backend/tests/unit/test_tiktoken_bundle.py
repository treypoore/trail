"""Bundled cl100k_base file: used when present, hash-checked, regex fallback logs a warning."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import inspect
from pathlib import Path

import pytest

import trail.pipeline.chunk as chunk

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "seed_tiktoken_cache.py"


def test_constants_match_installed_tiktoken() -> None:
    import tiktoken_ext.openai_public as pub

    src = inspect.getsource(pub.cl100k_base)
    assert chunk.CL100K_BPE_URL in src
    assert chunk.CL100K_BPE_SHA256 in src
    assert chunk.CL100K_PAT in src
    for name, rank in chunk.CL100K_SPECIAL_TOKENS.items():
        assert f"{rank}" in src
        assert name


def test_seed_script_and_runtime_agree_on_url_and_cache_name() -> None:
    spec = importlib.util.spec_from_file_location("seed_tiktoken_cache", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.CL100K_BPE_URL == chunk.CL100K_BPE_URL
    assert mod.CL100K_BPE_SHA256 == chunk.CL100K_BPE_SHA256
    assert hashlib.sha1(mod.CL100K_BPE_URL.encode()).hexdigest() == chunk.CL100K_CACHE_NAME


def test_load_bundled_encoding_rejects_a_bad_hash(tmp_path: Path) -> None:
    bad = tmp_path / chunk.CL100K_CACHE_NAME
    bad.write_bytes(base64.b64encode(b"a") + b" 0\n")
    with pytest.raises(ValueError, match="hash"):
        chunk.load_bundled_encoding(bad)


def test_bundled_file_is_used_when_present(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("tiktoken")
    chunk.get_tokenizer.cache_clear()
    monkeypatch.setattr(chunk, "bundled_bpe_path", lambda: tmp_path / "x")
    seen: list[Path] = []

    def fake_load(path: Path) -> object:
        seen.append(path)
        raise ValueError("unusable")

    monkeypatch.setattr(chunk, "load_bundled_encoding", fake_load)
    # tiktoken itself must not be consulted successfully either: force the approx fallback.
    import tiktoken

    monkeypatch.setattr(tiktoken, "get_encoding", lambda _n: (_ for _ in ()).throw(OSError()))
    try:
        tok = chunk.get_tokenizer()
    finally:
        chunk.get_tokenizer.cache_clear()
    assert seen == [tmp_path / "x"]
    assert isinstance(tok, chunk.ApproxTokenizer)


def test_bundled_path_none_when_absent(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(chunk, "__file__", str(tmp_path / "trail" / "pipeline" / "chunk.py"))
    assert chunk.bundled_bpe_path() is None


def test_bundled_path_found_at_bundle_root(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / "tiktoken_cache").mkdir()
    target = tmp_path / "tiktoken_cache" / chunk.CL100K_CACHE_NAME
    target.write_bytes(b"x")
    monkeypatch.setattr(chunk, "__file__", str(tmp_path / "trail" / "pipeline" / "chunk.py"))
    assert chunk.bundled_bpe_path() == target


def test_fallback_logs_a_warning_and_still_counts(monkeypatch: pytest.MonkeyPatch) -> None:
    import tiktoken

    chunk.get_tokenizer.cache_clear()
    monkeypatch.setattr(chunk, "bundled_bpe_path", lambda: None)
    monkeypatch.setattr(tiktoken, "get_encoding", lambda _n: (_ for _ in ()).throw(OSError("x")))
    warnings: list[str] = []

    class _Log:
        def warning(self, event: str, **_: object) -> None:
            warnings.append(event)

    monkeypatch.setattr(chunk, "log", _Log())
    try:
        assert chunk.count_tokens("hello world") > 0
    finally:
        chunk.get_tokenizer.cache_clear()
    assert warnings == ["tiktoken_unavailable_using_approx"]
