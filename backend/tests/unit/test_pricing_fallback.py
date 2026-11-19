"""Unknown model ids must never make a call free (the daily budget depends on it)."""

from __future__ import annotations

from decimal import Decimal

from trail.ai.pricing import estimate_cost_or_fallback, estimate_cost_usd


def test_dated_snapshot_prefix_matches_the_listed_model() -> None:
    assert estimate_cost_usd("claude-sonnet-5-5-20261101", 1_000_000) == Decimal("2.000000")


def test_unknown_model_gets_the_conservative_fallback() -> None:
    assert estimate_cost_usd("mystery-model", 10) is None
    assert estimate_cost_or_fallback("mystery-model", 1_000_000, 1_000_000) == Decimal("12.000000")
