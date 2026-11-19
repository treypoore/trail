"""Request/response models for ``/api/v1/tutor`` (ARCHITECTURE §5)."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

MAX_QUESTION_CHARS = 1000


class AllScope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["all"]


class SourceScope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["source"]
    id: uuid.UUID


class ConceptScope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["concept"]
    id: uuid.UUID


Scope = Annotated[AllScope | SourceScope | ConceptScope, Field(discriminator="type")]


class ThreadCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope: Scope = Field(default_factory=lambda: AllScope(type="all"))


class ThreadOut(BaseModel):
    id: uuid.UUID
    title: str | None
    scope: Scope
    created_at: dt.datetime


class ThreadList(BaseModel):
    items: list[ThreadOut]


class MessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_CHARS),
    ]


class CitationOut(BaseModel):
    n: int
    chunk_id: uuid.UUID
    source_id: uuid.UUID
    source_title: str | None = None
    cited_text: str


class SegmentOut(BaseModel):
    text: str
    citations: list[CitationOut] = Field(default_factory=list)


class MessageOut(BaseModel):
    id: uuid.UUID
    role: Literal["user", "assistant"]
    content: str
    segments: list[SegmentOut] | None = None
    grounded: bool | None = None
    partial: bool = False
    created_at: dt.datetime


class ThreadDetail(BaseModel):
    thread: ThreadOut
    messages: list[MessageOut]
