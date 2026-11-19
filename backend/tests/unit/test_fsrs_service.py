"""FSRS service: row mapping, scheduling behavior, preview == outcome (AC4.2)."""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass

import pytest

from trail.srs import fsrs_service as svc
from trail.srs.mastery import compute_mastery

NOW = dt.datetime(2026, 11, 19, 15, 0, tzinfo=dt.UTC)


@dataclass
class Row:
    id: uuid.UUID
    fsrs_state: int = 1
    fsrs_step: int | None = None
    stability: float | None = None
    difficulty: float | None = None
    due: dt.datetime = NOW
    last_review: dt.datetime | None = None
    is_new: bool = True


def _apply(row: Row, outcome: svc.ReviewOutcome) -> Row:
    return Row(id=row.id, **outcome.state.as_values())


def test_round_trip_new_and_reviewed() -> None:
    new = Row(id=uuid.uuid4())
    state = svc.from_fsrs_card(svc.to_fsrs_card(new), is_new=True)
    assert (state.fsrs_state, state.fsrs_step, state.stability, state.due) == (1, 0, None, NOW)

    reviewed = _apply(new, svc.review(new, 3, NOW))
    again = svc.from_fsrs_card(svc.to_fsrs_card(reviewed), is_new=False)
    for key, value in again.as_values().items():
        assert getattr(reviewed, key) == value


def test_again_on_new_card_is_due_within_minutes() -> None:
    out = svc.review(Row(id=uuid.uuid4()), 1, NOW, duration_ms=1200)
    assert dt.timedelta(0) < out.state.due - NOW <= dt.timedelta(minutes=10)
    assert out.state.is_new is False
    assert out.record.duration_ms == 1200
    assert out.record.retrievability_before is None
    assert out.record.due_before == NOW


def test_repeated_good_grows_interval_monotonically() -> None:
    row = Row(id=uuid.uuid4())
    now = NOW
    intervals: list[dt.timedelta] = []
    for _ in range(8):
        out = svc.review(row, 3, now)
        intervals.append(out.state.due - now)
        row = _apply(row, out)
        now = out.state.due  # review exactly when due
    assert intervals == sorted(intervals)
    assert intervals[-1] > dt.timedelta(days=7)
    assert row.fsrs_state == 2


def test_preview_equals_outcome_for_every_rating_and_state() -> None:
    row = Row(id=uuid.uuid4())
    now = NOW
    for step in range(7):
        previews = svc.preview(row, now, 0.9)
        assert set(previews) == {1, 2, 3, 4}
        for rating in (1, 2, 3, 4):
            out = svc.review(row, rating, now, desired_retention=0.9)
            assert out.state.due == previews[rating].due
            assert out.interval_text == previews[rating].interval_text
        out = svc.review(row, 3 if step % 3 else 1, now)
        row = _apply(row, out)
        now = out.state.due


def test_preview_interval_text_is_stable_across_time() -> None:
    """Previewed when the queue loads, submitted a few seconds later: same interval text."""
    start = Row(id=uuid.uuid4())
    row = _apply(start, svc.review(start, 3, NOW))
    later = row.due + dt.timedelta(seconds=40)
    shown = svc.preview(row, later, 0.9)
    got = svc.review(row, 3, later + dt.timedelta(seconds=7), desired_retention=0.9)
    assert got.interval_text == shown[3].interval_text


def test_higher_retention_schedules_sooner() -> None:
    row = Row(id=uuid.uuid4())
    out_lo = svc.review(row, 3, NOW, desired_retention=0.8)
    out_hi = svc.review(row, 3, NOW, desired_retention=0.95)
    assert out_lo.state.due >= out_hi.state.due


def test_invalid_rating_rejected() -> None:
    with pytest.raises(ValueError, match="rating"):
        svc.review(Row(id=uuid.uuid4()), 5, NOW)


@pytest.mark.parametrize(
    ("delta", "text"),
    [
        (dt.timedelta(seconds=20), "<1 min"),
        (dt.timedelta(minutes=1), "1 min"),
        (dt.timedelta(minutes=10), "10 min"),
        (dt.timedelta(hours=5), "5 h"),
        (dt.timedelta(days=1), "1 d"),
        (dt.timedelta(days=3), "3 d"),
        (dt.timedelta(days=60), "2 mo"),
        (dt.timedelta(days=800), "2 y"),
    ],
)
def test_format_interval(delta: dt.timedelta, text: str) -> None:
    assert svc.format_interval(delta) == text


def test_mastery_thresholds() -> None:
    assert compute_mastery([]) == "not_started"
    assert compute_mastery([(1, None, True)]) == "not_started"
    assert compute_mastery([(1, 0.5, False)]) == "learning"
    assert compute_mastery([(2, 5.0, False)]) == "reviewing"
    assert compute_mastery([(2, 30.0, False), (2, 40.0, False)]) == "mastered"
    assert compute_mastery([(2, 30.0, False), (3, 2.0, False)]) == "reviewing"
    assert compute_mastery([(2, 30.0, False), (1, 0.4, False), (3, 1.0, False)]) == "learning"
    # new (unreviewed) cards do not hold a concept back
    assert compute_mastery([(2, 30.0, False), (1, None, True)]) == "mastered"
