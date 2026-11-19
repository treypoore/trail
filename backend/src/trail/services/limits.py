"""Per-user daily limits (AI_SPEC §10). Days are UTC; the 429 says when the limit resets."""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from trail.config import Settings
from trail.db.repositories.sources import UsageRepository
from trail.errors import AppError


class RateLimitedError(AppError):
    def __init__(self, message: str, retry_after_s: int) -> None:
        super().__init__("rate_limited", message, 429, headers={"Retry-After": str(retry_after_s)})


def next_utc_midnight(now: dt.datetime) -> dt.datetime:
    return dt.datetime.combine(now.date() + dt.timedelta(days=1), dt.time(), tzinfo=dt.UTC)


async def consume_source_quota(
    session: AsyncSession,
    user_id: uuid.UUID,
    settings: Settings,
    *,
    now: dt.datetime | None = None,
) -> None:
    """Count one source against today's limit, in the caller's transaction.

    Over the limit: rolls the transaction back and raises 429 ``rate_limited``.
    """
    now = (now or dt.datetime.now(dt.UTC)).astimezone(dt.UTC)
    total = await UsageRepository(session).increment_sources(user_id, now.date())
    if total > settings.limit_sources_day:
        await session.rollback()
        reset = next_utc_midnight(now)
        raise RateLimitedError(
            f"You've reached today's limit of {settings.limit_sources_day} new sources. "
            f"It resets at {reset:%Y-%m-%d %H:%M} UTC.",
            retry_after_s=max(1, int((reset - now).total_seconds())),
        )
