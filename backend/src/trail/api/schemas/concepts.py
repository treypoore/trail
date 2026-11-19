"""Request/response models for ``/api/v1/concepts`` (ARCHITECTURE §5)."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from trail.db.models import ConceptStatus

MAX_NAME_CHARS = 200
MAX_DEFINITION_CHARS = 2000

Mastery = Literal["not_started", "learning", "reviewing", "mastered"]


class ConceptSummary(BaseModel):
    id: uuid.UUID
    name: str
    definition: str
    importance: int
    mastery: Mastery = "not_started"
    source_count: int
    mention_count: int
    user_edited: bool


class DefinitionChunk(BaseModel):
    source_id: uuid.UUID
    source_title: str | None
    chunk_id: uuid.UUID


class MentionOut(BaseModel):
    source_id: uuid.UUID
    source_title: str | None
    chunk_id: uuid.UUID
    evidence_quote: str


class ConceptCard(BaseModel):
    id: uuid.UUID
    front: str
    due: dt.datetime
    state: Literal["new", "learning", "review", "relearning"]


class ConceptDetail(ConceptSummary):
    definition_chunk: DefinitionChunk | None
    mentions: list[MentionOut]
    related: list[ConceptSummary] = Field(default_factory=list)
    cards: list[ConceptCard] = Field(default_factory=list)
    status: ConceptStatus


class ConceptList(BaseModel):
    items: list[ConceptSummary]
    next_cursor: str | None


class ConceptPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=MAX_NAME_CHARS)
    definition: str | None = Field(default=None, max_length=MAX_DEFINITION_CHARS)

    @field_validator("name", "definition")
    @classmethod
    def _not_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("may not be blank")
        return value

    @model_validator(mode="after")
    def _something_to_change(self) -> Self:
        if self.name is None and self.definition is None:
            raise ValueError("send name and/or definition")
        return self


class MergeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    into_id: uuid.UUID
