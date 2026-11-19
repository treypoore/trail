"""``/api/v1/review`` and ``/api/v1/cards``: queue, ratings, stats, edits (AC4.2-AC4.4, AC4.6)."""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Callable, Sequence

import httpx
from freezegun import freeze_time
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from trail.db.models import (
    Card,
    CardStatus,
    CardType,
    Concept,
    Correction,
    Review,
    Source,
    SourceKind,
    SourceStatus,
    User,
)

from ..conftest import TestUser

QUEUE = "/api/v1/review/queue"
STATS = "/api/v1/review/stats"
QUOTE = "Spacing beats cramming."
UTC = dt.UTC


async def _source(session: AsyncSession, user: TestUser, title: str = "Notes") -> Source:
    source = Source(
        user_id=user.id,
        kind=SourceKind.TEXT_NOTE,
        title=title,
        raw_text=QUOTE,
        status=SourceStatus.READY,
    )
    session.add(source)
    await session.flush()
    return source


async def _cards(
    session: AsyncSession,
    user: TestUser,
    n: int = 1,
    *,
    source: Source | None = None,
    concept: Concept | None = None,
    **fields: object,
) -> list[Card]:
    source = source or await _source(session, user)
    cards = [
        Card(
            user_id=user.id,
            source_id=source.id,
            concept_id=concept.id if concept else None,
            type=CardType.RECALL,
            prompt=f"Question {i}?",
            answer=f"Answer {i}",
            explanation="Because.",
            evidence_quote=QUOTE,
            prompt_version="card_gen/v1",
            created_at=dt.datetime(2026, 1, 1, tzinfo=UTC) + dt.timedelta(minutes=i),
            **fields,
        )
        for i in range(n)
    ]
    session.add_all(cards)
    await session.flush()
    return cards


async def _set_user(session: AsyncSession, user: TestUser, **values: object) -> None:
    await session.execute(update(User).where(User.id == user.id).values(**values))


def _reviewed(**extra: object) -> dict[str, object]:
    """Fields that make a card a reviewed, currently due Review-state card."""
    return {
        "is_new": False,
        "fsrs_state": 2,
        "stability": 5.0,
        "difficulty": 5.0,
        "last_review": dt.datetime(2026, 11, 1, tzinfo=UTC),
        "due": dt.datetime(2026, 11, 10, tzinfo=UTC),
        **extra,
    }


async def _rate(
    client: httpx.AsyncClient,
    user: TestUser,
    card_id: uuid.UUID | str,
    rating: int = 3,
    key: str | None = None,
) -> httpx.Response:
    headers = dict(user.headers)
    if key:
        headers["Idempotency-Key"] = key
    return await client.post(
        f"/api/v1/review/{card_id}", headers=headers, json={"rating": rating, "duration_ms": 1500}
    )


def _long(make_token: Callable[..., str], user: TestUser) -> TestUser:
    """A copy of ``user`` whose token outlives freezegun time travel."""
    token = make_token(user.id, user.email, exp=dt.timedelta(days=60))
    return TestUser(id=user.id, email=user.email, token=token)


def _ids(resp: httpx.Response) -> list[str]:
    return [i["card"]["id"] for i in resp.json()["items"]]


# ------------------------------------------------------------------------------------ queue
async def test_queue_due_first_oldest_first_then_new(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    source = await _source(db_session, user_a, "My source")
    new = await _cards(db_session, user_a, 2, source=source)
    due_late = (
        await _cards(
            db_session,
            user_a,
            source=source,
            **_reviewed(due=dt.datetime(2026, 11, 12, tzinfo=UTC)),
        )
    )[0]
    due_early = (
        await _cards(
            db_session, user_a, source=source, **_reviewed(due=dt.datetime(2026, 11, 5, tzinfo=UTC))
        )
    )[0]
    await _cards(  # reviewed but not yet due
        db_session, user_a, source=source, **_reviewed(due=dt.datetime(2099, 1, 1, tzinfo=UTC))
    )

    resp = await api_client.get(QUEUE, headers=user_a.headers)
    assert resp.status_code == 200
    ids = _ids(resp)
    assert ids == [str(due_early.id), str(due_late.id), str(new[0].id), str(new[1].id)]

    item = resp.json()["items"][0]
    assert set(item["preview"]) == {"again", "hard", "good", "easy"}
    assert item["card"]["front"] == "Question 0?"
    assert item["card"]["back"] == "Answer 0"
    assert item["card"]["evidence_quote"] == QUOTE
    assert item["card"]["source_title"] == "My source"
    assert item["card"]["source_id"] == str(source.id)
    assert item["card"]["state"] == "review"
    assert resp.json()["items"][2]["card"]["state"] == "new"


async def test_queue_excludes_suspended_and_deleted(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    keep, suspended, deleted = await _cards(db_session, user_a, 3)
    suspended.status = CardStatus.SUSPENDED
    deleted.status = CardStatus.DELETED
    await db_session.flush()
    resp = await api_client.get(QUEUE, headers=user_a.headers)
    assert _ids(resp) == [str(keep.id)]


async def test_queue_limit_and_filters(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    concept = Concept(user_id=user_a.id, name="Spacing", normalized_name="spacing", definition="d")
    db_session.add(concept)
    await db_session.flush()
    src1, src2 = await _source(db_session, user_a), await _source(db_session, user_a)
    a = await _cards(db_session, user_a, 2, source=src1, concept=concept)
    b = await _cards(db_session, user_a, 2, source=src2)

    assert len(_ids(await api_client.get(QUEUE, headers=user_a.headers, params={"limit": 3}))) == 3
    by_concept = await api_client.get(
        QUEUE, headers=user_a.headers, params={"concept_id": str(concept.id)}
    )
    assert _ids(by_concept) == [str(c.id) for c in a]
    assert by_concept.json()["items"][0]["card"]["concept_name"] == "Spacing"
    by_source = await api_client.get(
        QUEUE, headers=user_a.headers, params={"source_id": str(src2.id)}
    )
    assert _ids(by_source) == [str(c.id) for c in b]


async def test_queue_new_card_limit_resets_at_local_midnight_new_york(
    api_client: httpx.AsyncClient,
    db_session: AsyncSession,
    user_a: TestUser,
    make_token: Callable[..., str],
) -> None:
    """AC4.3: limit 5 -> at most 5 new cards per local day; resets at local midnight."""
    ua = _long(make_token, user_a)
    await _set_user(db_session, ua, daily_new_card_limit=5, timezone="America/New_York")
    await _cards(db_session, ua, 12)

    # 2026-11-19 22:00 New York (EST, UTC-5) = 2026-11-20 03:00 UTC.
    with freeze_time("2026-11-20T03:00:00Z"):
        queue = await api_client.get(QUEUE, headers=ua.headers, params={"limit": 20})
        assert len(_ids(queue)) == 5
        first_three = _ids(queue)[:3]
        for cid in first_three:
            assert (await _rate(api_client, ua, cid)).status_code == 200

        queue = await api_client.get(QUEUE, headers=ua.headers, params={"limit": 20})
        new_ids = [i["card"]["id"] for i in queue.json()["items"] if i["card"]["state"] == "new"]
        assert len(new_ids) == 2  # 5 - 3 started today
        stats = (await api_client.get(STATS, headers=ua.headers)).json()
        assert stats["new_available"] == 2

        for cid in new_ids:
            await _rate(api_client, ua, cid)
        queue = await api_client.get(QUEUE, headers=ua.headers, params={"limit": 20})
        assert [i for i in queue.json()["items"] if i["card"]["state"] == "new"] == []
        assert (await api_client.get(STATS, headers=ua.headers)).json()["new_available"] == 0

    # 23:59 local is still the same local day (04:59 UTC the next day).
    with freeze_time("2026-11-20T04:59:00Z"):
        queue = await api_client.get(QUEUE, headers=ua.headers)
        assert [i for i in queue.json()["items"] if i["card"]["state"] == "new"] == []

    # 00:01 local on the 20th = 05:01 UTC: a fresh allowance of 5.
    with freeze_time("2026-11-20T05:01:00Z"):
        queue = await api_client.get(QUEUE, headers=ua.headers, params={"limit": 20})
        new_items = [i for i in queue.json()["items"] if i["card"]["state"] == "new"]
        assert len(new_items) == 5


async def test_queue_limit_zero_serves_no_new_cards(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    await _set_user(db_session, user_a, daily_new_card_limit=0)
    await _cards(db_session, user_a, 3)
    assert (await api_client.get(QUEUE, headers=user_a.headers)).json()["items"] == []


# ---------------------------------------------------------------------------------- rating
async def test_review_updates_card_and_preview_equals_outcome(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    await _cards(db_session, user_a, 1)
    for rating, name in ((1, "again"), (2, "hard"), (3, "good"), (4, "easy")):
        # A fresh new card per rating, since rating mutates the card.
        card = (await _cards(db_session, user_a, 1))[0]
        queue = await api_client.get(QUEUE, headers=user_a.headers, params={"limit": 100})
        shown = next(i for i in queue.json()["items"] if i["card"]["id"] == str(card.id))["preview"]
        resp = await _rate(api_client, user_a, card.id, rating)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["interval_text"] == shown[name]["interval_text"]
        # the shown due is computed from queue-load time; the returned due from submit time
        shown_due = dt.datetime.fromisoformat(shown[name]["due"])
        got_due = dt.datetime.fromisoformat(body["due"])
        assert abs((got_due - shown_due).total_seconds()) < 30
        assert body["card"]["id"] == str(card.id)
        assert body["card"]["state"] in {"learning", "review"}
        row = await db_session.get(Card, card.id, populate_existing=True)
        assert row is not None
        assert row.is_new is False
        assert row.due == got_due
        assert row.last_review is not None


async def test_review_again_on_new_card_due_in_minutes(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    (card,) = await _cards(db_session, user_a, 1)
    before = dt.datetime.now(UTC)
    body = (await _rate(api_client, user_a, card.id, 1)).json()
    due = dt.datetime.fromisoformat(body["due"])
    assert dt.timedelta(0) < due - before < dt.timedelta(minutes=5)
    assert body["interval_text"] in {"1 min", "<1 min"}


async def test_review_writes_one_review_row_with_details(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    (card,) = await _cards(db_session, user_a, 1)
    await _rate(api_client, user_a, card.id, 3, key="k-1")
    rows = (
        (await db_session.execute(select(Review).where(Review.card_id == card.id))).scalars().all()
    )
    assert len(rows) == 1
    row = rows[0]
    assert (row.rating, row.duration_ms, row.idempotency_key) == (3, 1500, "k-1")
    assert row.user_id == user_a.id
    assert row.due_after > row.due_before


async def test_review_idempotency_key_creates_one_review(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    """AC4.4: a double-submitted rating with the same key creates one review row."""
    (card,) = await _cards(db_session, user_a, 1)
    first = await _rate(api_client, user_a, card.id, 3, key="same-key")
    second = await _rate(api_client, user_a, card.id, 3, key="same-key")
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    count = await db_session.scalar(
        select(func.count()).select_from(Review).where(Review.card_id == card.id)
    )
    assert count == 1

    # A new key is a new review.
    third = await _rate(api_client, user_a, card.id, 3, key="other-key")
    assert third.status_code == 200
    count = await db_session.scalar(
        select(func.count()).select_from(Review).where(Review.card_id == card.id)
    )
    assert count == 2


async def test_idempotency_key_reused_for_another_card_is_409(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    one, two = await _cards(db_session, user_a, 2)
    assert (await _rate(api_client, user_a, one.id, 3, key="k")).status_code == 200
    resp = await _rate(api_client, user_a, two.id, 3, key="k")
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "conflict"


async def test_idempotency_keys_are_per_user(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser, user_b: TestUser
) -> None:
    (a_card,) = await _cards(db_session, user_a, 1)
    (b_card,) = await _cards(db_session, user_b, 1)
    assert (await _rate(api_client, user_a, a_card.id, 3, key="shared")).status_code == 200
    assert (await _rate(api_client, user_b, b_card.id, 3, key="shared")).status_code == 200


async def test_review_validation_and_states(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    suspended, deleted = await _cards(db_session, user_a, 2)
    suspended.status = CardStatus.SUSPENDED
    deleted.status = CardStatus.DELETED
    await db_session.flush()
    for bad in (0, 5, "3", None):
        resp = await api_client.post(
            f"/api/v1/review/{suspended.id}", headers=user_a.headers, json={"rating": bad}
        )
        assert resp.status_code == 422
        assert resp.json()["error"]["code"] == "validation_error"
    assert (await _rate(api_client, user_a, suspended.id)).status_code == 409
    assert (await _rate(api_client, user_a, deleted.id)).status_code == 404
    assert (await _rate(api_client, user_a, uuid.uuid4())).status_code == 404


async def test_review_tolerates_mcq_selected_field(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    (card,) = await _cards(db_session, user_a, 1)
    resp = await api_client.post(
        f"/api/v1/review/{card.id}",
        headers=user_a.headers,
        json={"rating": 3, "duration_ms": 10, "mcq_selected": 2},
    )
    assert resp.status_code == 200


async def test_user_b_cannot_review_or_see_user_a_cards(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser, user_b: TestUser
) -> None:
    (card,) = await _cards(db_session, user_a, 1)
    resp = await _rate(api_client, user_b, card.id, 3, key="steal")
    assert resp.status_code == 404
    queue = await api_client.get(QUEUE, headers=user_b.headers)
    assert queue.json()["items"] == []
    count = await db_session.scalar(select(func.count()).select_from(Review))
    assert count == 0


# ----------------------------------------------------------------------------------- stats
async def test_stats_hand_computed(
    api_client: httpx.AsyncClient,
    db_session: AsyncSession,
    user_a: TestUser,
    user_b: TestUser,
    make_token: Callable[..., str],
) -> None:
    await _set_user(db_session, user_a, timezone="America/New_York", daily_new_card_limit=3)
    due1, due2, later = await _cards(
        db_session, user_a, 3, **_reviewed(due=dt.datetime(2026, 11, 18, tzinfo=UTC))
    )
    later.due = dt.datetime(2030, 1, 1, tzinfo=UTC)
    await _cards(db_session, user_a, 5)  # 5 new, limit 3
    (b_card,) = await _cards(db_session, user_b, 1, **_reviewed())

    # "now" = 2026-11-19 10:00 NY (15:00 UTC). Review days (NY local):
    # 11-19 (3 reviews: ratings 1,3,4), 11-18 (rating 2), 11-17 (rating 3), 11-15 (rating 4).
    # 11-16 has none, so the streak is 3 (19, 18, 17); dots oldest first 11-13..11-19.
    def at(day: int, hour: int) -> dt.datetime:
        return dt.datetime(2026, 11, day, hour, tzinfo=UTC)

    stamps = [(19, 14, 1), (19, 13, 3), (19, 12, 4), (18, 15, 2), (17, 15, 3), (15, 15, 4)]
    for day, hour, rating in stamps:
        db_session.add(
            Review(
                user_id=user_a.id,
                card_id=due1.id,
                rating=rating,
                reviewed_at=at(day, hour),
                due_before=at(day, hour),
                due_after=at(day, hour),
            )
        )
    # 9 days ago: outside the 7 day window. User B's review must never count for A.
    db_session.add(
        Review(
            user_id=user_a.id,
            card_id=due1.id,
            rating=1,
            reviewed_at=at(10, 15),
            due_before=at(10, 15),
            due_after=at(10, 15),
        )
    )
    db_session.add(
        Review(
            user_id=user_b.id,
            card_id=b_card.id,
            rating=1,
            reviewed_at=at(19, 14),
            due_before=at(19, 14),
            due_after=at(19, 14),
        )
    )
    await db_session.flush()

    with freeze_time("2026-11-19T15:00:00Z"):
        resp = await api_client.get(STATS, headers=_long(make_token, user_a).headers)
    assert resp.status_code == 200
    stats = resp.json()
    assert stats["due_today"] == 2  # due1 and due2; `later` is in 2030
    # due1 was first reviewed on 11-10 (outside today) -> 0 new cards started today; limit 3.
    assert stats["new_available"] == 3
    assert stats["reviews_7d"] == 6
    assert stats["recall_rate_7d"] == 5 / 6  # ratings 1,3,4,2,3,4 -> five are >= 2
    assert stats["streak"] == 3
    assert stats["streak_days"] == [False, False, True, False, True, True, True]
    del due2


async def test_stats_empty_and_streak_survives_until_midnight(
    api_client: httpx.AsyncClient,
    db_session: AsyncSession,
    user_a: TestUser,
    make_token: Callable[..., str],
) -> None:
    resp = await api_client.get(STATS, headers=user_a.headers)
    assert resp.json() == {
        "due_today": 0,
        "new_available": 0,
        "reviews_7d": 0,
        "recall_rate_7d": None,
        "streak": 0,
        "streak_days": [False] * 7,
    }
    (card,) = await _cards(db_session, user_a, 1, **_reviewed())
    yesterday = dt.datetime(2026, 11, 18, 15, tzinfo=UTC)
    db_session.add(
        Review(
            user_id=user_a.id,
            card_id=card.id,
            rating=3,
            reviewed_at=yesterday,
            due_before=yesterday,
            due_after=yesterday,
        )
    )
    await db_session.flush()
    with freeze_time("2026-11-19T15:00:00Z"):  # nothing reviewed yet today
        long = _long(make_token, user_a)
        stats = (await api_client.get(STATS, headers=long.headers)).json()
    assert stats["streak"] == 1
    assert stats["streak_days"][-2:] == [True, False]


async def test_stats_isolated_between_users(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser, user_b: TestUser
) -> None:
    await _cards(db_session, user_a, 4, **_reviewed())
    await _cards(db_session, user_a, 4)
    resp = await api_client.get(STATS, headers=user_b.headers)
    assert resp.json()["due_today"] == 0
    assert resp.json()["new_available"] == 0


# -------------------------------------------------------------------------------- card edits
async def test_patch_card_edit_logs_correction_and_keeps_evidence(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    (card,) = await _cards(db_session, user_a, 1)
    resp = await api_client.patch(
        f"/api/v1/cards/{card.id}",
        headers=user_a.headers,
        json={"front": "  New front?  ", "explanation": ""},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["front"] == "New front?"
    assert body["explanation"] is None
    assert body["user_edited"] is True
    assert body["evidence_quote"] == QUOTE
    rows = (
        (await db_session.execute(select(Correction).where(Correction.entity_id == card.id)))
        .scalars()
        .all()
    )
    assert [(r.entity_type, r.action) for r in rows] == [("card", "edit")]
    assert rows[0].before["front"] == "Question 0?"
    assert rows[0].after["front"] == "New front?"


async def test_patch_card_suspend_unsuspend(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    (card,) = await _cards(db_session, user_a, 1)
    url = f"/api/v1/cards/{card.id}"
    resp = await api_client.patch(url, headers=user_a.headers, json={"status": "suspended"})
    assert resp.json()["status"] == "suspended"
    assert resp.json()["user_edited"] is False
    assert _ids(await api_client.get(QUEUE, headers=user_a.headers)) == []
    resp = await api_client.patch(url, headers=user_a.headers, json={"status": "active"})
    assert resp.json()["status"] == "active"
    assert _ids(await api_client.get(QUEUE, headers=user_a.headers)) == [str(card.id)]
    actions = (
        (
            await db_session.execute(
                select(Correction.action)
                .where(Correction.entity_id == card.id)
                .order_by(Correction.created_at, Correction.id)
            )
        )
        .scalars()
        .all()
    )
    assert sorted(actions) == ["suspend", "unsuspend"]


async def test_patch_card_validation(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    (card,) = await _cards(db_session, user_a, 1)
    url = f"/api/v1/cards/{card.id}"
    for bad in ({}, {"front": "  "}, {"status": "deleted"}, {"evidence_quote": "x"}):
        resp = await api_client.patch(url, headers=user_a.headers, json=bad)
        assert resp.status_code == 422, bad
        assert resp.json()["error"]["code"] == "validation_error"


async def test_delete_card_soft_deletes_with_correction(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    (card,) = await _cards(db_session, user_a, 1)
    resp = await api_client.delete(f"/api/v1/cards/{card.id}", headers=user_a.headers)
    assert resp.status_code == 204
    row = await db_session.get(Card, card.id, populate_existing=True)
    assert row is not None
    assert row.status == CardStatus.DELETED
    actions = (
        (await db_session.execute(select(Correction.action).where(Correction.entity_id == card.id)))
        .scalars()
        .all()
    )
    assert actions == ["delete"]
    assert _ids(await api_client.get(QUEUE, headers=user_a.headers)) == []
    again = await api_client.delete(f"/api/v1/cards/{card.id}", headers=user_a.headers)
    assert again.status_code == 404
    patch = await api_client.patch(
        f"/api/v1/cards/{card.id}", headers=user_a.headers, json={"front": "x"}
    )
    assert patch.status_code == 404


async def test_user_b_cannot_edit_or_delete_user_a_card_and_nothing_changes(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser, user_b: TestUser
) -> None:
    (card,) = await _cards(db_session, user_a, 1)
    url = f"/api/v1/cards/{card.id}"
    assert (
        await api_client.patch(url, headers=user_b.headers, json={"front": "hacked"})
    ).status_code == 404
    assert (await api_client.delete(url, headers=user_b.headers)).status_code == 404
    row = await db_session.get(Card, card.id, populate_existing=True)
    assert row is not None
    assert (row.prompt, row.status) == ("Question 0?", CardStatus.ACTIVE)
    count = await db_session.scalar(select(func.count()).select_from(Correction))
    assert count == 0


# ------------------------------------------------------------------------------- mastery
async def test_concept_mastery_and_cards_from_fsrs_state(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    concept = Concept(user_id=user_a.id, name="Spacing", normalized_name="spacing", definition="d")
    db_session.add(concept)
    await db_session.flush()
    url = f"/api/v1/concepts/{concept.id}"

    detail = (await api_client.get(url, headers=user_a.headers)).json()
    assert detail["mastery"] == "not_started"
    assert detail["cards"] == []

    cards: Sequence[Card] = await _cards(db_session, user_a, 2, concept=concept)
    detail = (await api_client.get(url, headers=user_a.headers)).json()
    assert detail["mastery"] == "not_started"  # new cards do not count
    assert [c["state"] for c in detail["cards"]] == ["new", "new"]
    assert set(detail["cards"][0]) == {"id", "front", "due", "state"}

    assert (await _rate(api_client, user_a, cards[0].id, 1)).status_code == 200
    detail = (await api_client.get(url, headers=user_a.headers)).json()
    assert detail["mastery"] == "learning"
    listed = (await api_client.get("/api/v1/concepts", headers=user_a.headers)).json()
    assert listed["items"][0]["mastery"] == "learning"

    cards[0].fsrs_state, cards[0].stability, cards[0].is_new = 2, 40.0, False
    await db_session.flush()
    detail = (await api_client.get(url, headers=user_a.headers)).json()
    assert detail["mastery"] == "mastered"
    assert {c["state"] for c in detail["cards"]} == {"review", "new"}
