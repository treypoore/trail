"""pipeline/youtube.py: ID parsing only; the module must never fetch (deadline scope cut)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from trail.pipeline import youtube

SRC = Path(__file__).resolve().parents[2] / "src" / "trail"


@pytest.mark.parametrize(
    ("url", "video_id"),
    [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://youtube.com/watch?v=dQw4w9WgXcQ&t=42s", "dQw4w9WgXcQ"),
        ("https://m.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ?si=abc", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/shorts/a_b-c_d-e_f", "a_b-c_d-e_f"),
        ("https://www.youtube.com/embed/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://WWW.YOUTUBE.COM/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ],
)
def test_parse_video_id(url: str, video_id: str) -> None:
    assert youtube.parse_video_id(url) == video_id


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=short",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ1",  # 12 chars
        "https://www.youtube.com/watch?v=dQw4w9WgX$Q",
        "https://www.youtube.com/",
        "https://youtu.be/",
        "https://notyoutube.com/watch?v=dQw4w9WgXcQ",
        "https://youtube.com.evil.example/watch?v=dQw4w9WgXcQ",
        "https://music.youtube.com/watch?v=dQw4w9WgXcQ",
    ],
)
def test_parse_video_id_rejects(url: str) -> None:
    assert youtube.parse_video_id(url) is None


def test_hosts_and_helpers() -> None:
    assert youtube.is_youtube_url("https://youtu.be/dQw4w9WgXcQ")
    assert not youtube.is_youtube_url("https://example.com/watch?v=dQw4w9WgXcQ")
    assert youtube.default_title("dQw4w9WgXcQ") == "YouTube video dQw4w9WgXcQ"
    assert youtube.canonical_url("dQw4w9WgXcQ") == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert "Show transcript" in youtube.NEEDS_INPUT_MESSAGE


def test_no_module_imports_youtube_transcript_api() -> None:
    offenders = []
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            if any(n.split(".")[0] == "youtube_transcript_api" for n in names):
                offenders.append(str(path))
    assert offenders == []
