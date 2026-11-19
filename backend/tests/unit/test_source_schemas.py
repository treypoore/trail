"""api/schemas/sources.py: kind x field validation, URL rules, size limits."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from trail.api.schemas.sources import SourceCreate, SourcePatch
from trail.db.models import SourceKind


def test_text_note_ok_and_title_trimmed() -> None:
    body = SourceCreate(kind=SourceKind.TEXT_NOTE, text="hello", title="  T  ")
    assert body.title == "T"


@pytest.mark.parametrize(
    "payload",
    [
        {"kind": "text_note"},
        {"kind": "text_note", "text": "   "},
        {"kind": "text_note", "text": "x", "url": "https://example.com"},
        {"kind": "article_url"},
        {"kind": "article_url", "url": "https://example.com", "text": "x"},
        {"kind": "article_url", "url": "file:///etc/passwd"},
        {"kind": "article_url", "url": "ftp://example.com/x"},
        {"kind": "article_url", "url": "javascript:alert(1)"},
        {"kind": "article_url", "url": "example.com/no-scheme"},
        {"kind": "article_url", "url": "https://example.com/" + "a" * 2050},
        {"kind": "youtube_url", "url": "https://example.com/watch?v=dQw4w9WgXcQ"},
        {"kind": "youtube_url", "url": "https://youtube.com/watch?v=bad"},
        {"kind": "text_note", "text": "x", "title": "t" * 301},
        {"kind": "podcast", "url": "https://example.com"},
        {"kind": "text_note", "text": "x", "extra": 1},
    ],
)
def test_invalid(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        SourceCreate.model_validate(payload)


def test_youtube_host_as_article_is_reclassified() -> None:
    body = SourceCreate.model_validate(
        {"kind": "article_url", "url": "https://youtu.be/dQw4w9WgXcQ?t=3"}
    )
    assert body.kind == SourceKind.YOUTUBE_URL
    assert body.url == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def test_text_over_limit_is_too_large_error() -> None:
    with pytest.raises(ValidationError) as err:
        SourceCreate.model_validate({"kind": "transcript", "text": "x" * 200_001})
    assert err.value.errors()[0]["type"] == "too_large"
    SourceCreate.model_validate({"kind": "transcript", "text": "x" * 200_000})


def test_patch_requires_a_change() -> None:
    with pytest.raises(ValidationError):
        SourcePatch.model_validate({})
    with pytest.raises(ValidationError):
        SourcePatch.model_validate({"title": "  "})
    assert SourcePatch.model_validate({"title": " New "}).title == "New"
