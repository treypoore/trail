"""Main-text extraction from fetched HTML with trafilatura (ARCHITECTURE §7 step 2)."""

from __future__ import annotations

from dataclasses import dataclass

import trafilatura

from trail.pipeline.clean import normalize_text

MIN_ARTICLE_CHARS = 300
MAX_TEXT_CHARS = 200_000
EXTRACT_EMPTY = "extract_empty"
TOO_LARGE = "too_large"
MAX_TITLE_CHARS = 300
MAX_AUTHOR_CHARS = 300


class ExtractError(Exception):
    def __init__(self, code: str, reason: str) -> None:
        super().__init__(f"{code}: {reason}")
        self.code = code
        self.reason = reason


@dataclass(frozen=True, slots=True)
class Extracted:
    text: str
    title: str | None
    author: str | None


def _short(value: str | None, limit: int) -> str | None:
    if not value:
        return None
    value = " ".join(value.split())
    return value[:limit] or None


def check_size(text: str, *, min_chars: int = 1) -> None:
    if len(text) > MAX_TEXT_CHARS:
        raise ExtractError(TOO_LARGE, f"{len(text)} chars over {MAX_TEXT_CHARS}")
    if len(text) < min_chars:
        raise ExtractError(EXTRACT_EMPTY, f"{len(text)} chars under {min_chars}")


def extract_article(content: str, *, content_type: str = "text/html") -> Extracted:
    """Main text, title and author. Raises ``ExtractError`` (extract_empty / too_large)."""
    if content_type == "text/plain":
        text = normalize_text(content)
        check_size(text, min_chars=MIN_ARTICLE_CHARS)
        return Extracted(text=text, title=None, author=None)
    doc = trafilatura.bare_extraction(
        content,
        with_metadata=True,
        include_comments=False,
        include_tables=True,
        include_images=False,
        include_links=False,
    )
    raw_text = getattr(doc, "text", None) if doc is not None else None
    text = normalize_text(raw_text or "")
    check_size(text, min_chars=MIN_ARTICLE_CHARS)
    return Extracted(
        text=text,
        title=_short(getattr(doc, "title", None), MAX_TITLE_CHARS),
        author=_short(getattr(doc, "author", None), MAX_AUTHOR_CHARS),
    )
