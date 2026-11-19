"""Request/response models for ``/api/v1/me``."""

from __future__ import annotations

import datetime as dt
import uuid
import zoneinfo
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DAILY_NEW_CARD_LIMIT_MIN = 0
DAILY_NEW_CARD_LIMIT_MAX = 200
DESIRED_RETENTION_MIN = 0.70
DESIRED_RETENTION_MAX = 0.97


@lru_cache(maxsize=1)
def _timezones() -> frozenset[str]:
    return frozenset(zoneinfo.available_timezones())


def is_valid_timezone(name: str) -> bool:
    return name in _timezones()


class MeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    timezone: str
    daily_new_card_limit: int
    desired_retention: float
    created_at: dt.datetime


class MeUpdate(BaseModel):
    """PATCH body. Only the fields sent are changed; ``null`` is not allowed for any field."""

    model_config = ConfigDict(extra="forbid")

    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    daily_new_card_limit: int | None = Field(
        default=None, ge=DAILY_NEW_CARD_LIMIT_MIN, le=DAILY_NEW_CARD_LIMIT_MAX, strict=True
    )
    desired_retention: float | None = Field(
        default=None, ge=DESIRED_RETENTION_MIN, le=DESIRED_RETENTION_MAX, allow_inf_nan=False
    )

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str | None) -> str | None:
        if value is not None and not is_valid_timezone(value):
            raise ValueError("must be an IANA timezone name, e.g. America/New_York")
        return value

    @field_validator("desired_retention")
    @classmethod
    def _two_decimals(cls, value: float | None) -> float | None:
        # Stored as numeric(3,2); round here so the response equals what was stored.
        return None if value is None else round(value, 2)

    @model_validator(mode="after")
    def _no_nulls(self) -> MeUpdate:
        for name in self.model_fields_set:
            if getattr(self, name) is None:
                raise ValueError(f"{name} may not be null")
        return self

    def changes(self) -> dict[str, object]:
        return {name: getattr(self, name) for name in self.model_fields_set}


class DeleteAccountRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: Literal["DELETE"]
