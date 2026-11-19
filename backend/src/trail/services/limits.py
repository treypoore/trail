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


async def consume_tutor_quota(
    session: AsyncSession,
    user_id: uuid.UUID,
    settings: Settings,
    *,
    now: dt.datetime | None = None,
) -> None:
    """Count one tutor question against today's limit and commit it before the LLM call.

    The count is never refunded. Over the limit: 429 ``rate_limited`` with ``Retry-After``
    (the over-limit attempt is still counted, which is harmless: the day resets it).
    """
    now = (now or dt.datetime.now(dt.UTC)).astimezone(dt.UTC)
    total = await UsageRepository(session).increment_tutor_questions(user_id, now.date())
    await session.commit()
    if total > settings.limit_tutor_day:
        reset = next_utc_midnight(now)
        raise RateLimitedError(
            f"You've reached today's limit of {settings.limit_tutor_day} tutor questions. "
            f"It resets at {reset:%Y-%m-%d %H:%M} UTC.",
            retry_after_s=max(1, int((reset - now).total_seconds())),
        )


async def check_global_budget(
    session: AsyncSession, settings: Settings, *, now: dt.datetime | None = None
) -> None:
    """Refuse AI work (503 ``ai_unavailable``) once today's (UTC) estimated spend hits the cap."""
    now = (now or dt.datetime.now(dt.UTC)).astimezone(dt.UTC)
    day_start = dt.datetime.combine(now.date(), dt.time(), tzinfo=dt.UTC)
    spent = await UsageRepository(session).llm_spend_since(day_start)
    if spent >= settings.llm_daily_budget_usd:
        raise AppError(
            "ai_unavailable",
            "The tutor is paused for today to keep costs in check. Please try again tomorrow.",
            503,
        )
