"""Text cleanup and content hashing (ARCHITECTURE §7 step 2).

- :func:`normalize_text`: NFC, ``\\r\\n`` → ``\\n``, zero-width characters removed, runs of spaces
  and tabs collapsed, lines stripped, at most one blank line between paragraphs.
- :func:`clean_transcript`: strips ``[hh:mm:ss]`` / ``(mm:ss)`` timestamps and bare timestamps at
  the start of a line, then :func:`normalize_text`. Speaker labels ("ALICE:") and filler words are
  kept as plain text.
- :func:`content_hash`: sha256 of the whitespace-insensitive text, for per-user de-duplication.

All three are idempotent: applying one twice gives the same result as applying it once.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata

# Zero-width space/non-joiner/joiner, word joiner, BOM, soft hyphen.
_ZERO_WIDTH_RE = re.compile("[\u200b\u200c\u200d\u2060\ufeff\u00ad]")
_SPACES_RE = re.compile("[ \t\f\v\u00a0]+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")
_TS = r"\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?"
_BRACKETED_TS_RE = re.compile(rf"[\[(]\s*{_TS}\s*[\])]")
_LEADING_TS_RE = re.compile(rf"(?m)^[ \t]*{_TS}(?:\s*-->\s*{_TS})?[ \t]*")


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _ZERO_WIDTH_RE.sub("", text)
    lines = [_SPACES_RE.sub(" ", line).strip() for line in text.split("\n")]
    text = "\n".join(lines)
    return _BLANK_LINES_RE.sub("\n\n", text).strip()


def clean_transcript(text: str) -> str:
    text = _ZERO_WIDTH_RE.sub("", text)
    text = _BRACKETED_TS_RE.sub(" ", text)
    text = _LEADING_TS_RE.sub("", text)
    return normalize_text(text)


def prepare_text(kind: str, text: str) -> str:
    """The cleaned text the pipeline stores and chunks, for a source of ``kind``."""
    if kind in ("transcript", "youtube_url"):
        return clean_transcript(text)
    return normalize_text(text)


def content_hash(text: str) -> str:
    """sha256 hex of the text with all whitespace runs collapsed to one space."""
    return hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()
