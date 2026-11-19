"""``app.reviews``. Every method takes ``user_id`` and filters by it. Repositories never commit."""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import func, select

from trail.db.models import Review
from trail.db.repositories.base import UserScopedRepository


class ReviewRepository(UserScopedRepository):
    async def by_idempotency_key(self, user_id: uuid.UUID, key: str) -> Review | None:
        stmt = select(Review).where(Review.user_id == user_id, Review.idempotency_key == key)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def add(
        self,
        user_id: uuid.UUID,
        card_id: uuid.UUID,
        *,
        rating: int,
        reviewed_at: dt.datetime,
        duration_ms: int | None,
        due_before: dt.datetime,
        due_after: dt.datetime,
        retrievability_before: float | None,
        idempotency_key: str | None,
    ) -> Review:
        row = Review(
            user_id=user_id,
            card_id=card_id,
            rating=rating,
            reviewed_at=reviewed_at,
            duration_ms=duration_ms,
            due_before=due_before,
            due_after=due_after,
            retrievability_before=retrievability_before,
            idempotency_key=idempotency_key,
        )
        self.session.add(row)
        await self.session.flush()
        return row

    async def new_cards_started_since(self, user_id: uuid.UUID, since: dt.datetime) -> int:
        """Cards whose first-ever review is at or after ``since`` (the daily new-card count)."""
        first = (
            select(func.min(Review.reviewed_at).label("first"))
            .where(Review.user_id == user_id)
            .group_by(Review.card_id)
            .subquery()
        )
        stmt = select(func.count()).select_from(first).where(first.c.first >= since)
        return int(await self.session.scalar(stmt) or 0)

    async def count_since(self, user_id: uuid.UUID, since: dt.datetime) -> tuple[int, int]:
        """``(reviews, reviews rated >= 2)`` since ``since``."""
        stmt = select(func.count(), func.count().filter(Review.rating >= 2)).where(
            Review.user_id == user_id, Review.reviewed_at >= since
        )
        total, recalled = (await self.session.execute(stmt)).one()
        return int(total), int(recalled)

    async def local_review_days(
        self, user_id: uuid.UUID, tz_name: str, since: dt.datetime
    ) -> set[dt.date]:
        """Distinct local calendar days (in ``tz_name``) with at least one review."""
        day = func.date(func.timezone(tz_name, Review.reviewed_at))
        stmt = select(day).where(Review.user_id == user_id, Review.reviewed_at >= since).distinct()
        return {d for (d,) in (await self.session.execute(stmt)).all()}
