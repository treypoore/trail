"""FSRS scheduling (AI_SPEC §6, D8, D9). Pure functions; no I/O.

Coded against the pinned ``fsrs==6.3.3``: ``Scheduler(desired_retention=...)``,
``Scheduler.review_card(card, rating, review_datetime)`` -> ``(Card, ReviewLog)``, ``Card`` with
``State`` 1 Learning / 2 Review / 3 Relearning. The user self-rates; nothing here grades.

Determinism: py-fsrs fuzzes intervals of 2.5+ days with the global ``random``. A preview and the
real review would then disagree, so :class:`_Scheduler` draws the fuzz from an RNG seeded by the
card's state and the rating. The same card state and rating give the same interval whether it
is previewed or submitted, so the interval the UI shows is the interval that comes back (AC4.2).
"""

from __future__ import annotations

import datetime as dt
import random
import uuid
from dataclasses import dataclass
from typing import Any, Protocol

import fsrs
from fsrs import Card as FsrsCard
from fsrs import Rating, State

RATINGS: tuple[int, ...] = (1, 2, 3, 4)
PREVIEW_KEYS: dict[int, str] = {1: "again", 2: "hard", 3: "good", 4: "easy"}
MAX_DB_INT = 2**63 - 1


class CardRow(Protocol):
    """The slice of ``app.cards`` that FSRS reads."""

    id: uuid.UUID
    fsrs_state: int
    fsrs_step: int | None
    stability: float | None
    difficulty: float | None
    due: dt.datetime
    last_review: dt.datetime | None
    is_new: bool


@dataclass(frozen=True, slots=True)
class CardState:
    """Values written back to ``app.cards`` after a review."""

    fsrs_state: int
    fsrs_step: int | None
    stability: float | None
    difficulty: float | None
    due: dt.datetime
    last_review: dt.datetime | None
    is_new: bool

    def as_values(self) -> dict[str, Any]:
        return {
            "fsrs_state": self.fsrs_state,
            "fsrs_step": self.fsrs_step,
            "stability": self.stability,
            "difficulty": self.difficulty,
            "due": self.due,
            "last_review": self.last_review,
            "is_new": self.is_new,
        }


@dataclass(frozen=True, slots=True)
class ReviewRecord:
    """Values for the ``app.reviews`` row (the caller adds ids and the idempotency key)."""

    rating: int
    reviewed_at: dt.datetime
    duration_ms: int | None
    due_before: dt.datetime
    due_after: dt.datetime
    retrievability_before: float | None


@dataclass(frozen=True, slots=True)
class ReviewOutcome:
    state: CardState
    record: ReviewRecord
    interval_text: str


@dataclass(frozen=True, slots=True)
class PreviewEntry:
    due: dt.datetime
    interval_text: str


class _Scheduler(fsrs.Scheduler):
    """``Scheduler`` whose fuzz is deterministic per (card state, rating); see module docstring."""

    _fuzz_seed: str = ""

    def _get_fuzzed_interval(self, *, interval: dt.timedelta) -> dt.timedelta:
        import fsrs.scheduler as module

        original = module.random
        module.random = random.Random(self._fuzz_seed).random  # type: ignore[attr-defined]
        try:
            return super()._get_fuzzed_interval(interval=interval)
        finally:
            module.random = original  # type: ignore[attr-defined]


def make_scheduler(desired_retention: float) -> fsrs.Scheduler:
    return _Scheduler(desired_retention=float(desired_retention), enable_fuzzing=True)


def _utc(value: dt.datetime) -> dt.datetime:
    return value.astimezone(dt.UTC)


def to_fsrs_card(row: CardRow) -> FsrsCard:
    """DB row -> ``fsrs.Card``. A never-reviewed card is Learning, step 0, no stability."""
    return FsrsCard(
        card_id=row.id.int & MAX_DB_INT,
        state=State(row.fsrs_state),
        step=row.fsrs_step,
        stability=row.stability,
        difficulty=row.difficulty,
        due=_utc(row.due),
        last_review=_utc(row.last_review) if row.last_review else None,
    )


def from_fsrs_card(card: FsrsCard, *, is_new: bool) -> CardState:
    """``fsrs.Card`` -> column values (inverse of :func:`to_fsrs_card`)."""
    return CardState(
        fsrs_state=int(card.state),
        fsrs_step=card.step,
        stability=card.stability,
        difficulty=card.difficulty,
        due=card.due,
        last_review=card.last_review,
        is_new=is_new,
    )


def _schedule(
    scheduler: fsrs.Scheduler, row: CardRow, rating: int, now: dt.datetime
) -> tuple[FsrsCard, float | None]:
    card = to_fsrs_card(row)
    retrievability = (
        scheduler.get_card_retrievability(card, now) if card.stability is not None else None
    )
    seed = f"{row.id}|{row.fsrs_state}|{row.stability}|{row.last_review}|{rating}"
    if isinstance(scheduler, _Scheduler):
        scheduler._fuzz_seed = seed
    reviewed, _log = scheduler.review_card(card, Rating(rating), _utc(now))
    return reviewed, retrievability


def format_interval(delta: dt.timedelta) -> str:
    """'<1 min', '10 min', '5 h', '3 d', '2 mo', '1 y'."""
    seconds = max(0.0, delta.total_seconds())
    if seconds < 60:
        return "<1 min"
    minutes = round(seconds / 60)
    if minutes < 60:
        return f"{minutes} min"
    hours = round(seconds / 3600)
    if hours < 24:
        return f"{hours} h"
    days = round(seconds / 86400)
    if days < 30:
        return f"{days} d"
    if days < 365:
        return f"{round(days / 30)} mo"
    return f"{round(days / 365)} y"


def preview(
    row: CardRow, now: dt.datetime, desired_retention: float = 0.9
) -> dict[int, PreviewEntry]:
    """The due time and interval text each rating would produce, without changing anything."""
    scheduler = make_scheduler(desired_retention)
    out: dict[int, PreviewEntry] = {}
    for rating in RATINGS:
        reviewed, _ = _schedule(scheduler, row, rating, now)
        out[rating] = PreviewEntry(reviewed.due, format_interval(reviewed.due - _utc(now)))
    return out


def review(
    row: CardRow,
    rating: int,
    now: dt.datetime,
    duration_ms: int | None = None,
    desired_retention: float = 0.9,
) -> ReviewOutcome:
    """Apply a self-rated review: the new card state plus the review record."""
    if rating not in RATINGS:
        raise ValueError("rating must be 1-4")
    scheduler = make_scheduler(desired_retention)
    reviewed, retrievability = _schedule(scheduler, row, rating, now)
    return ReviewOutcome(
        state=from_fsrs_card(reviewed, is_new=False),
        record=ReviewRecord(
            rating=rating,
            reviewed_at=_utc(now),
            duration_ms=duration_ms,
            due_before=_utc(row.due),
            due_after=reviewed.due,
            retrievability_before=retrievability,
        ),
        interval_text=format_interval(reviewed.due - _utc(now)),
    )
