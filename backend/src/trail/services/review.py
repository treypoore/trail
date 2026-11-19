"""Review service: queue, rating, stats and card edits. Every query is scoped to ``user_id``.

The user self-rates and FSRS state is computed in code (CLAUDE rule 5, D9). Time is the
user's local day (``users.timezone``) for the daily new-card limit and the streak.
"""

from __future__ import annotations

import datetime as dt
import uuid
import zoneinfo
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from trail.api.schemas.review import (
    CardOut,
    CardPatch,
    IntervalPreview,
    QueueItem,
    QueueResponse,
    RatingPreview,
    ReviewResponse,
    ReviewStats,
)
from trail.db.models import Card, CardStatus, User
from trail.db.repositories.cards import CardRepository, CardView
from trail.db.repositories.corrections import CorrectionRepository
from trail.db.repositories.reviews import ReviewRepository
from trail.db.repositories.users import UserRepository
from trail.errors import AppError, NotFoundError
from trail.srs import fsrs_service
from trail.srs.mastery import card_state_label

CARD_NOT_FOUND = "Card not found"
MAX_IDEMPOTENCY_KEY_CHARS = 200


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _tz(user: User) -> zoneinfo.ZoneInfo:
    try:
        return zoneinfo.ZoneInfo(user.timezone)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        return zoneinfo.ZoneInfo("UTC")


def local_day_start(user: User, now: dt.datetime) -> dt.datetime:
    """Start (00:00 local, as UTC) of the user's current local day."""
    tz = _tz(user)
    local = now.astimezone(tz)
    return dt.datetime.combine(local.date(), dt.time(), tzinfo=tz).astimezone(dt.UTC)


async def _user(session: AsyncSession, user_id: uuid.UUID) -> User:
    user = await UserRepository(session).get(user_id)
    if user is None:
        raise NotFoundError("User not found")
    return user


def card_out(view: CardView) -> CardOut:
    card = view.card
    return CardOut(
        id=card.id,
        type=card.type.value,
        front=card.prompt,
        back=card.answer,
        explanation=card.explanation,
        evidence_quote=card.evidence_quote,
        source_id=card.source_id,
        source_title=view.source_title,
        chunk_id=card.chunk_id,
        concept_id=card.concept_id,
        concept_name=view.concept_name,
        status=card.status,
        user_edited=card.user_edited,
        state=card_state_label(card.fsrs_state, card.is_new),
        due=card.due,
    )


def _preview(card: Card, now: dt.datetime, retention: float) -> RatingPreview:
    p = fsrs_service.preview(card, now, retention)
    entries = {
        name: IntervalPreview(due=p[rating].due, interval_text=p[rating].interval_text)
        for rating, name in fsrs_service.PREVIEW_KEYS.items()
    }
    return RatingPreview(**entries)


async def new_allowance(session: AsyncSession, user: User, now: dt.datetime) -> int:
    """New cards still allowed today: the daily limit minus cards first reviewed today."""
    started = await ReviewRepository(session).new_cards_started_since(
        user.id, local_day_start(user, now)
    )
    return max(0, user.daily_new_card_limit - started)


async def get_queue(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    limit: int,
    concept_id: uuid.UUID | None,
    source_id: uuid.UUID | None,
) -> QueueResponse:
    user = await _user(session, user_id)
    now = utcnow()
    cards = CardRepository(session)
    retention = float(user.desired_retention)
    due = await cards.due_cards(user_id, now, limit, concept_id, source_id)
    room = min(limit - len(due), await new_allowance(session, user, now))
    new = await cards.new_cards(user_id, room, concept_id, source_id)
    items = [
        QueueItem(card=card_out(v), preview=_preview(v.card, now, retention)) for v in [*due, *new]
    ]
    return QueueResponse(items=items, next_due=await cards.next_due(user_id))


async def _result(view: CardView, due: dt.datetime, interval_text: str) -> ReviewResponse:
    return ReviewResponse(due=due, interval_text=interval_text, card=card_out(view))


async def submit_review(
    session: AsyncSession,
    user_id: uuid.UUID,
    card_id: uuid.UUID,
    *,
    rating: int,
    duration_ms: int | None,
    idempotency_key: str | None,
) -> ReviewResponse:
    if idempotency_key is not None and not 0 < len(idempotency_key) <= MAX_IDEMPOTENCY_KEY_CHARS:
        raise AppError("validation_error", "Idempotency-Key: invalid length", 422)
    user = await _user(session, user_id)
    cards = CardRepository(session)
    reviews = ReviewRepository(session)

    if idempotency_key is not None:
        replay = await _replay(session, user_id, card_id, idempotency_key)
        if replay is not None:
            return replay

    card = await cards.get(user_id, card_id, for_update=True)
    if card is None:
        raise NotFoundError(CARD_NOT_FOUND)
    if card.status != CardStatus.ACTIVE:
        raise AppError("conflict", "This card is suspended.", 409)

    outcome = fsrs_service.review(
        card, rating, utcnow(), duration_ms, float(user.desired_retention)
    )
    try:
        async with session.begin_nested():
            await reviews.add(
                user_id,
                card_id,
                idempotency_key=idempotency_key,
                **_record_values(outcome.record),
            )
    except IntegrityError:
        # A concurrent request with the same key won the race: return its result.
        if idempotency_key is not None:
            replay = await _replay(session, user_id, card_id, idempotency_key)
            if replay is not None:
                return replay
        raise
    await cards.update(user_id, card_id, **outcome.state.as_values())
    await session.commit()
    view = await cards.get_view(user_id, card_id)
    if view is None:  # pragma: no cover - the row was just locked and updated
        raise NotFoundError(CARD_NOT_FOUND)
    return await _result(view, outcome.record.due_after, outcome.interval_text)


def _record_values(record: fsrs_service.ReviewRecord) -> dict[str, Any]:
    return {
        "rating": record.rating,
        "reviewed_at": record.reviewed_at,
        "duration_ms": record.duration_ms,
        "due_before": record.due_before,
        "due_after": record.due_after,
        "retrievability_before": record.retrievability_before,
    }


async def _replay(
    session: AsyncSession, user_id: uuid.UUID, card_id: uuid.UUID, key: str
) -> ReviewResponse | None:
    """The stored result of an earlier request with this key, if any."""
    prior = await ReviewRepository(session).by_idempotency_key(user_id, key)
    if prior is None:
        return None
    if prior.card_id != card_id:
        raise AppError("conflict", "Idempotency-Key was already used for another card.", 409)
    view = await CardRepository(session).get_view(user_id, card_id)
    if view is None:
        raise NotFoundError(CARD_NOT_FOUND)
    text = fsrs_service.format_interval(prior.due_after - prior.reviewed_at)
    return await _result(view, prior.due_after, text)


async def get_stats(session: AsyncSession, user_id: uuid.UUID) -> ReviewStats:
    user = await _user(session, user_id)
    now = utcnow()
    cards = CardRepository(session)
    reviews = ReviewRepository(session)

    new_total = await cards.count_new(user_id)
    allowance = await new_allowance(session, user, now)
    total, recalled = await reviews.count_since(user_id, now - dt.timedelta(days=7))

    today = now.astimezone(_tz(user)).date()
    days = await reviews.local_review_days(user_id, user.timezone, now - dt.timedelta(days=400))
    streak = 0
    day = today if today in days else today - dt.timedelta(days=1)
    while day in days:
        streak += 1
        day -= dt.timedelta(days=1)

    return ReviewStats(
        due_today=await cards.count_due(user_id, now),
        new_available=min(new_total, allowance),
        reviews_7d=total,
        recall_rate_7d=(recalled / total) if total else None,
        streak=streak,
        streak_days=[today - dt.timedelta(days=6 - i) in days for i in range(7)],
    )


# --------------------------------------------------------------------------- card edits
def _snapshot(card: Card) -> dict[str, Any]:
    return {
        "front": card.prompt,
        "back": card.answer,
        "explanation": card.explanation,
        "status": card.status.value,
    }


async def patch_card(
    session: AsyncSession, user_id: uuid.UUID, card_id: uuid.UUID, body: CardPatch
) -> CardOut:
    cards = CardRepository(session)
    card = await cards.get(user_id, card_id, for_update=True)
    if card is None:
        raise NotFoundError(CARD_NOT_FOUND)
    before = _snapshot(card)
    sent = body.model_fields_set
    values: dict[str, Any] = {}
    if "front" in sent and body.front is not None:
        values["prompt"] = body.front
    if "back" in sent and body.back is not None:
        values["answer"] = body.back
    if "explanation" in sent:
        values["explanation"] = (body.explanation or "").strip() or None
    content_edit = bool(values)
    if body.status is not None:
        values["status"] = CardStatus(body.status)
    if content_edit:
        values["user_edited"] = True  # the evidence quote is never touched
    # Skip no-op edits so the corrections log only holds real changes.
    attrs = {"prompt": "front", "answer": "back", "explanation": "explanation"}
    changed = {k: v for k, v in values.items() if k in attrs and getattr(card, k) != v}
    status_changed = "status" in values and values["status"] != card.status
    if not changed and not status_changed:
        view = await cards.get_view(user_id, card_id)
        assert view is not None
        return card_out(view)
    await cards.update(user_id, card_id, **values)
    after = {**before, **{attrs[k]: v for k, v in changed.items()}}
    if status_changed:
        after["status"] = values["status"].value
    corrections = CorrectionRepository(session)
    if changed:
        await corrections.log(user_id, "card", card_id, "edit", before, after)
    if status_changed:
        action = "suspend" if values["status"] == CardStatus.SUSPENDED else "unsuspend"
        await corrections.log(
            user_id,
            "card",
            card_id,
            action,
            {"status": before["status"]},
            {"status": after["status"]},
        )
    await session.commit()
    view = await cards.get_view(user_id, card_id)
    assert view is not None
    return card_out(view)


async def delete_card(session: AsyncSession, user_id: uuid.UUID, card_id: uuid.UUID) -> None:
    cards = CardRepository(session)
    card = await cards.get(user_id, card_id, for_update=True)
    if card is None:
        raise NotFoundError(CARD_NOT_FOUND)
    before = _snapshot(card)
    await cards.update(user_id, card_id, status=CardStatus.DELETED)
    await CorrectionRepository(session).log(
        user_id, "card", card_id, "delete", before, {"status": CardStatus.DELETED.value}
    )
    await session.commit()
