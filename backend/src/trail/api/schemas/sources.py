"""Request/response models for ``/api/v1/sources`` (ARCHITECTURE §5, SECURITY §4)."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Self
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_core import PydanticCustomError

from trail.db.models import SourceKind, SourceStatus
from trail.errors import TOO_LARGE_ERROR_TYPE
from trail.pipeline import youtube

MAX_TEXT_CHARS = 200_000
MAX_TITLE_CHARS = 300
MAX_URL_CHARS = 2048
DETAIL_PREVIEW_CHARS = 2000
URL_KINDS: frozenset[SourceKind] = frozenset({SourceKind.ARTICLE_URL, SourceKind.YOUTUBE_URL})
TEXT_KINDS: frozenset[SourceKind] = frozenset({SourceKind.TEXT_NOTE, SourceKind.TRANSCRIPT})


def _check_text(value: str | None) -> str | None:
    if value is None:
        return None
    if len(value) > MAX_TEXT_CHARS:
        raise PydanticCustomError(
            TOO_LARGE_ERROR_TYPE,
            "Text is too long: the limit is 200,000 characters. Split it into smaller sources.",
        )
    if not value.strip():
        raise ValueError("text may not be blank")
    return value


def _check_title(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def validate_http_url(value: str) -> str:
    """Absolute http(s) URL, ≤ 2,048 chars, with a host. Raises ``ValueError`` otherwise."""
    value = value.strip()
    if len(value) > MAX_URL_CHARS:
        raise ValueError(f"URL is longer than {MAX_URL_CHARS} characters")
    try:
        parts = urlsplit(value)
        host = parts.hostname
        _ = parts.port  # raises ValueError for a non-numeric or out-of-range port
    except ValueError as exc:
        raise ValueError("not a valid URL") from exc
    if parts.scheme.lower() not in ("http", "https"):
        raise ValueError("URL must start with http:// or https://")
    if not host:
        raise ValueError("URL must be absolute, with a host")
    if "@" in parts.netloc or parts.username is not None or parts.password is not None:
        raise ValueError("URL may not contain credentials (user:password@)")
    if any(c.isspace() for c in value):
        raise ValueError("URL may not contain spaces")
    return value


class SourceCreate(BaseModel):
    """``POST /sources``. URL kinds take ``url``; text kinds take ``text``.

    A YouTube URL sent as ``article_url`` is re-classified as ``youtube_url``.
    """

    model_config = ConfigDict(extra="forbid")

    kind: SourceKind
    url: str | None = Field(default=None, max_length=MAX_URL_CHARS)
    text: str | None = Field(default=None, description="Max 200,000 characters (413 above).")
    title: str | None = Field(default=None, max_length=MAX_TITLE_CHARS)

    @field_validator("text")
    @classmethod
    def _text_ok(cls, value: str | None) -> str | None:
        return _check_text(value)

    @field_validator("title")
    @classmethod
    def _title_ok(cls, value: str | None) -> str | None:
        return _check_title(value)

    @model_validator(mode="after")
    def _kind_fields(self) -> Self:
        if self.kind in URL_KINDS:
            if self.url is None:
                raise ValueError(f"url is required for kind {self.kind.value}")
            if self.text is not None:
                raise ValueError(f"text is not allowed for kind {self.kind.value}")
            self.url = validate_http_url(self.url)
            if self.kind == SourceKind.ARTICLE_URL and youtube.is_youtube_url(self.url):
                self.kind = SourceKind.YOUTUBE_URL
            if self.kind == SourceKind.YOUTUBE_URL:
                video_id = youtube.parse_video_id(self.url)
                if video_id is None:
                    raise ValueError("not a YouTube video URL with a valid video id")
                self.url = youtube.canonical_url(video_id)
        else:
            if self.text is None:
                raise ValueError(f"text is required for kind {self.kind.value}")
            if self.url is not None:
                raise ValueError(f"url is not allowed for kind {self.kind.value}")
        return self


class SourcePatch(BaseModel):
    """``PATCH /sources/{id}``: rename, or supply the transcript while ``needs_input``."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=MAX_TITLE_CHARS)
    text: str | None = Field(default=None, description="Only while status is needs_input.")

    @field_validator("text")
    @classmethod
    def _text_ok(cls, value: str | None) -> str | None:
        return _check_text(value)

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("title may not be blank")
        return None if value is None else value.strip()

    @model_validator(mode="after")
    def _something_to_change(self) -> Self:
        if self.title is None and self.text is None:
            raise ValueError("send title and/or text")
        return self


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: SourceKind
    url: str | None
    title: str | None
    author: str | None
    status: SourceStatus
    status_detail: str | None
    error_code: str | None
    char_count: int | None
    concept_count: int
    card_count: int
    created_at: dt.datetime
    processed_at: dt.datetime | None


class SourceDetail(SourceOut):
    text_preview: str | None = Field(description="The first 2,000 characters of the text.")
    text_truncated: bool


class SourceList(BaseModel):
    items: list[SourceOut]
    next_cursor: str | None


class CreateSourceResponse(BaseModel):
    source: SourceOut
    job_id: uuid.UUID | None = Field(description="Null when duplicate is true (no new job).")
    duplicate: bool = False


class RetrySourceResponse(BaseModel):
    source: SourceOut
    job_id: uuid.UUID


class ChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_id: uuid.UUID
    ordinal: int
    text: str
    token_count: int
    start_char: int
    end_char: int
