"""api/schemas/me.py validation rules (ARCHITECTURE §4 ranges)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from trail.api.schemas.me import DeleteAccountRequest, MeUpdate, is_valid_timezone


@pytest.mark.parametrize("tz", ["America/New_York", "UTC", "Europe/Berlin", "Asia/Kolkata"])
def test_known_timezones_accepted(tz: str) -> None:
    assert is_valid_timezone(tz)
    assert MeUpdate(timezone=tz).changes() == {"timezone": tz}


@pytest.mark.parametrize("tz", ["Nowhere/City", "/etc/localtime", "../UTC", "america/new_york"])
def test_unknown_timezones_rejected(tz: str) -> None:
    with pytest.raises(ValidationError):
        MeUpdate(timezone=tz)


def test_changes_only_includes_sent_fields() -> None:
    assert MeUpdate.model_validate({"daily_new_card_limit": 5}).changes() == {
        "daily_new_card_limit": 5
    }
    assert MeUpdate.model_validate({}).changes() == {}


def test_retention_rounded_to_two_places() -> None:
    assert MeUpdate(desired_retention=0.8549).desired_retention == 0.85


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_retention_rejects_non_finite(value: float) -> None:
    with pytest.raises(ValidationError):
        MeUpdate(desired_retention=value)


def test_delete_confirmation_is_exact() -> None:
    assert DeleteAccountRequest(confirm="DELETE").confirm == "DELETE"
    with pytest.raises(ValidationError):
        DeleteAccountRequest.model_validate({"confirm": "Delete"})
