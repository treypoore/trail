"""Concept mastery from the FSRS state of the concept's cards (replaces the Phase 3 stub).

Only active cards that have been reviewed at least once count (``is_new`` False). Thresholds:

- ``not_started``: no reviewed cards.
- ``mastered``: every reviewed card is in the Review state and the mean stability is at least
  ``MASTERED_MEAN_STABILITY_DAYS`` (21 days: recall stays above the retention target for 3 weeks).
- ``reviewing``: at least half of the reviewed cards are in the Review state (graduated from
  learning) but the mastered bar is not met.
- ``learning``: otherwise (most reviewed cards are still Learning or Relearning).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

Mastery = Literal["not_started", "learning", "reviewing", "mastered"]

REVIEW_STATE = 2
MASTERED_MEAN_STABILITY_DAYS = 21.0


def compute_mastery(cards: Iterable[tuple[int, float | None, bool]]) -> Mastery:
    """``cards`` are ``(fsrs_state, stability, is_new)`` of the concept's active cards."""
    reviewed = [(state, stability) for state, stability, is_new in cards if not is_new]
    if not reviewed:
        return "not_started"
    in_review = [s for state, s in reviewed if state == REVIEW_STATE]
    mean_stability = sum(s or 0.0 for _, s in reviewed) / len(reviewed)
    if len(in_review) == len(reviewed) and mean_stability >= MASTERED_MEAN_STABILITY_DAYS:
        return "mastered"
    if len(in_review) * 2 >= len(reviewed):
        return "reviewing"
    return "learning"


def card_state_label(
    fsrs_state: int, is_new: bool
) -> Literal["new", "learning", "review", "relearning"]:
    if is_new:
        return "new"
    return {2: "review", 3: "relearning"}.get(fsrs_state, "learning")  # type: ignore[return-value]
