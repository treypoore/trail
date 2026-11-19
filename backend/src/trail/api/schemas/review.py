"""Request/response models for ``/api/v1/review`` and ``/api/v1/cards`` (ARCHITECTURE §5)."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from trail.db.models import CardStatus

MAX_CARD_TEXT_CHARS = 2000
CardStateLabel = Literal["new", "learning", "review", "relearning"]


class CardOut(BaseModel):
    id: uuid.UUID
    type: Literal["recall", "mcq"]
    front: str
    back: str
    explanation: str | None
    evidence_quote: str
    source_id: uuid.UUID
    source_title: str | None
    chunk_id: uuid.UUID | None
    concept_id: uuid.UUID | None
    concept_name: str | None
    status: CardStatus
    user_edited: bool
    state: CardStateLabel
    due: dt.datetime


class IntervalPreview(BaseModel):
    due: dt.datetime
    interval_text: str


class RatingPreview(BaseModel):
    again: IntervalPreview
    hard: IntervalPreview
    good: IntervalPreview
    easy: IntervalPreview


class QueueItem(BaseModel):
    card: CardOut
    preview: RatingPreview


class QueueResponse(BaseModel):
    items: list[QueueItem]
    next_due: dt.datetime | None  # earliest due among reviewed active cards (empty-state copy)


class ReviewRequest(BaseModel):
    # mcq_selected may be sent by newer clients; MCQ is out of scope, so it is ignored.
    model_config = ConfigDict(extra="ignore")

    rating: int = Field(ge=1, le=4, strict=True)
    duration_ms: int | None = Field(default=None, ge=0, le=86_400_000, strict=True)


class ReviewResponse(BaseModel):
    due: dt.datetime
    interval_text: str
    card: CardOut


class ReviewStats(BaseModel):
    due_today: int  # reviewed cards due now or earlier (what the queue serves first)
    new_available: int  # new cards the queue can still serve today (limit minus started today)
    reviews_7d: int
    recall_rate_7d: float | None  # share of the last 7 days' reviews rated >= 2; null if none
    streak: int  # consecutive local days with a review, ending today (or yesterday)
    streak_days: list[bool]  # last 7 local days, oldest first, today last


class CardPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    front: str | None = Field(default=None, max_length=MAX_CARD_TEXT_CHARS)
    back: str | None = Field(default=None, max_length=MAX_CARD_TEXT_CHARS)
    explanation: str | None = Field(default=None, max_length=MAX_CARD_TEXT_CHARS)
    status: Literal["active", "suspended"] | None = None

    @field_validator("front", "back")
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
        if not self.model_fields_set:
            raise ValueError("send front, back, explanation and/or status")
        return self
