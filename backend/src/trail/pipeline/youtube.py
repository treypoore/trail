"""YouTube URL parsing (SECURITY §4) and the paste-transcript fallback (PRD Flow C, D13).

Deadline-mode scope cut (James, 2026-11-19): there is NO transcript fetching. This module only
parses and validates the video ID; a YouTube source always goes to ``needs_input`` with
:data:`NEEDS_INPUT_MESSAGE`, whatever ``ENABLE_YT_FETCH`` says. It must never import or call
``youtube_transcript_api`` (a test enforces it).
"""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

YOUTUBE_HOSTS: frozenset[str] = frozenset(
    {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
)
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
# Path prefixes on youtube.com whose next segment is the video id.
_PATH_PREFIXES = ("shorts", "embed", "live", "v")

NEEDS_INPUT_MESSAGE = (
    "YouTube didn't share the transcript with us. Open the video → ⋯ → Show transcript → "
    "copy and paste it here."
)


def host_of(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""


def is_youtube_url(url: str) -> bool:
    return host_of(url) in YOUTUBE_HOSTS


def parse_video_id(url: str) -> str | None:
    """The 11-character video id of a YouTube URL, or ``None`` if it has no valid one."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = (parts.hostname or "").lower().rstrip(".")
    if host not in YOUTUBE_HOSTS:
        return None
    segments = [s for s in parts.path.split("/") if s]
    candidate: str | None = None
    if host == "youtu.be":
        candidate = segments[0] if segments else None
    elif segments[:1] == ["watch"]:
        values = parse_qs(parts.query).get("v")
        candidate = values[0] if values else None
    elif len(segments) >= 2 and segments[0] in _PATH_PREFIXES:
        candidate = segments[1]
    if candidate and VIDEO_ID_RE.fullmatch(candidate):
        return candidate
    return None


def canonical_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def default_title(video_id: str) -> str:
    return f"YouTube video {video_id}"
