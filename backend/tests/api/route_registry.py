"""Registry of every ``/api/v1`` route, for the two-user isolation tests (SECURITY §2).

Every route must be classified here; ``test_isolation.py`` fails when one is missing.

- ``ID_ROUTES``: routes with a path parameter. Each entry seeds a resource owned by user A and
  returns the path params; user B must get **404** (not 403) on it.
- ``SELF_ROUTES``: routes without path params that act on the caller only (``/me`` ...).
  Their isolation is asserted by dedicated tests in ``test_isolation.py``.
- ``LIST_ROUTES``: collection endpoints; B's listing must never contain A's items (later phases).

Later phases extend these lists when they add routes.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from trail.db.models import (
    Card,
    CardType,
    Chunk,
    Concept,
    Source,
    SourceKind,
    SourceStatus,
    TutorThread,
)

# seed(session, owner_user_id) -> path params for a resource owned by that user
Seeder = Callable[[AsyncSession, uuid.UUID], Awaitable[dict[str, str]]]


@dataclass(frozen=True)
class IdRoute:
    method: str
    path: str  # FastAPI path template, e.g. "/api/v1/sources/{source_id}"
    seed: Seeder
    json: dict[str, Any] | None = None
    headers: dict[str, str] = field(default_factory=dict)

    @property
    def key(self) -> tuple[str, str]:
        return (self.method, self.path)


@dataclass(frozen=True)
class ListRoute:
    method: str
    path: str
    seed: Seeder  # returns {"id": <A's item id>}
    items_key: str = "items"

    @property
    def key(self) -> tuple[str, str]:
        return (self.method, self.path)


# ------------------------------------------------------------------------------- seeders
async def _seed_source(
    session: AsyncSession, owner: uuid.UUID, status: SourceStatus = SourceStatus.READY
) -> Source:
    source = Source(
        user_id=owner,
        kind=SourceKind.TEXT_NOTE,
        title="Owner A's private notes",
        raw_text="Spacing beats cramming.",
        status=status,
    )
    session.add(source)
    await session.flush()
    return source


async def seed_source(session: AsyncSession, owner: uuid.UUID) -> dict[str, str]:
    return {"source_id": str((await _seed_source(session, owner)).id)}


async def seed_failed_source(session: AsyncSession, owner: uuid.UUID) -> dict[str, str]:
    source = await _seed_source(session, owner, SourceStatus.FAILED)
    return {"source_id": str(source.id)}


async def seed_needs_input_source(session: AsyncSession, owner: uuid.UUID) -> dict[str, str]:
    source = await _seed_source(session, owner, SourceStatus.NEEDS_INPUT)
    return {"source_id": str(source.id)}


async def seed_chunk(session: AsyncSession, owner: uuid.UUID) -> dict[str, str]:
    source = await _seed_source(session, owner)
    chunk = Chunk(
        user_id=owner,
        source_id=source.id,
        ordinal=0,
        text="Spacing beats cramming.",
        token_count=4,
        start_char=0,
        end_char=23,
    )
    session.add(chunk)
    await session.flush()
    return {"source_id": str(source.id), "chunk_id": str(chunk.id)}


async def seed_source_for_list(session: AsyncSession, owner: uuid.UUID) -> dict[str, str]:
    return {"id": (await seed_source(session, owner))["source_id"]}


async def seed_concept(session: AsyncSession, owner: uuid.UUID) -> dict[str, str]:
    concept = Concept(
        user_id=owner,
        name="Spaced repetition",
        normalized_name="spaced repetition",
        definition="Reviewing at growing intervals.",
        importance=3,
    )
    session.add(concept)
    await session.flush()
    return {"concept_id": str(concept.id)}


async def seed_concept_for_list(session: AsyncSession, owner: uuid.UUID) -> dict[str, str]:
    return {"id": (await seed_concept(session, owner))["concept_id"]}


async def seed_card(session: AsyncSession, owner: uuid.UUID) -> dict[str, str]:
    ids = await seed_chunk(session, owner)
    card = Card(
        user_id=owner,
        source_id=uuid.UUID(ids["source_id"]),
        chunk_id=uuid.UUID(ids["chunk_id"]),
        type=CardType.RECALL,
        prompt="What beats cramming?",
        answer="Spacing.",
        evidence_quote="Spacing beats cramming.",
        prompt_version="card_gen/v1",
    )
    session.add(card)
    await session.flush()
    return {"card_id": str(card.id)}


async def seed_card_for_list(session: AsyncSession, owner: uuid.UUID) -> dict[str, str]:
    return {"id": (await seed_card(session, owner))["card_id"]}


async def seed_thread(session: AsyncSession, owner: uuid.UUID) -> dict[str, str]:
    thread = TutorThread(user_id=owner, scope={"type": "all"}, title="A's private thread")
    session.add(thread)
    await session.flush()
    return {"thread_id": str(thread.id)}


async def seed_thread_for_list(session: AsyncSession, owner: uuid.UUID) -> dict[str, str]:
    return {"id": (await seed_thread(session, owner))["thread_id"]}


SOURCE = "/api/v1/sources/{source_id}"
CARD = "/api/v1/cards/{card_id}"
CONCEPT = "/api/v1/concepts/{concept_id}"

ID_ROUTES: list[IdRoute] = [
    IdRoute("GET", SOURCE, seed_source),
    IdRoute("PATCH", SOURCE, seed_needs_input_source, json={"title": "B was here"}),
    IdRoute("DELETE", SOURCE, seed_source),
    IdRoute("POST", SOURCE + "/retry", seed_failed_source),
    IdRoute("GET", SOURCE + "/chunks/{chunk_id}", seed_chunk),
    IdRoute("GET", CONCEPT, seed_concept),
    IdRoute("PATCH", CONCEPT, seed_concept, json={"name": "B was here"}),
    IdRoute("DELETE", CONCEPT, seed_concept),
    # The cross-tenant into_id case is in test_concepts_api.py.
    IdRoute("POST", "/api/v1/review/{card_id}", seed_card, json={"rating": 3, "duration_ms": 900}),
    IdRoute("PATCH", CARD, seed_card, json={"front": "B was here"}),
    IdRoute("DELETE", CARD, seed_card),
    IdRoute("GET", "/api/v1/tutor/threads/{thread_id}", seed_thread),
    IdRoute(
        "POST",
        "/api/v1/tutor/threads/{thread_id}/messages",
        seed_thread,
        json={"question": "What beats cramming?"},
    ),
    IdRoute("POST", CONCEPT + "/merge", seed_concept, json={"into_id": str(uuid.uuid4())}),
]

LIST_ROUTES: list[ListRoute] = [
    ListRoute("GET", "/api/v1/sources", seed_source_for_list),
    ListRoute("GET", "/api/v1/concepts", seed_concept_for_list),
    ListRoute("GET", "/api/v1/review/queue", seed_card_for_list),
    ListRoute("GET", "/api/v1/tutor/threads", seed_thread_for_list),
]

SELF_ROUTES: set[tuple[str, str]] = {
    ("GET", "/api/v1/me"),
    ("PATCH", "/api/v1/me"),
    ("GET", "/api/v1/me/export"),
    ("GET", "/api/v1/review/stats"),  # caller-only aggregates; see test_review_api.py
    ("DELETE", "/api/v1/me"),
    ("POST", "/api/v1/sources"),  # creates for the caller only; see test_sources_api.py
    ("POST", "/api/v1/tutor/threads"),  # creates for the caller; cross-tenant scope: test_tutor_api
}

# Routes that need no auth at all. Must stay tiny.
PUBLIC_ROUTES: set[tuple[str, str]] = {("GET", "/healthz")}
