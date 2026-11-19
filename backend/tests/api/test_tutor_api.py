"""``/api/v1/tutor``: threads, limits, budget, validation, isolation (AC5.5, AC5.6 routes)."""

from __future__ import annotations

import sys
import types
import uuid

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from trail.api.schemas.tutor import MessageOut
from trail.config import Settings
from trail.db.models import (
    Concept,
    ConceptStatus,
    Source,
    SourceKind,
    SourceStatus,
    TutorMessage,
)
from trail.db.repositories.tutor import TutorRepository
from trail.db.session import SessionFactory

from ..conftest import TestUser

THREADS = "/api/v1/tutor/threads"


@pytest.fixture
def fake_ask(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace ``services.tutor.ask`` with a stub that persists user then assistant."""
    calls: list[str] = []

    async def ask(
        session_factory: SessionFactory,
        llm: object,
        embedder: object,
        settings: Settings,
        *,
        user_id: uuid.UUID,
        thread_id: uuid.UUID,
        question: str,
    ) -> MessageOut:
        calls.append(question)
        async with session_factory() as session:
            repo = TutorRepository(session)
            await repo.add_message(user_id, thread_id, "user", question)
            msg = await repo.add_message(
                user_id,
                thread_id,
                "assistant",
                "Spacing beats cramming. [1]",
                segments=[{"text": "Spacing beats cramming.", "citations": []}],
                grounded=True,
                partial=False,
                retrieved=[],
            )
            await session.commit()
        return MessageOut(
            id=msg.id,
            role="assistant",
            content=msg.content,
            segments=msg.segments,
            grounded=True,
            partial=False,
            created_at=msg.created_at,
        )

    try:
        from trail.services import tutor as module
    except ImportError:
        module = types.ModuleType("trail.services.tutor")
        monkeypatch.setitem(sys.modules, "trail.services.tutor", module)
        import trail.services

        monkeypatch.setattr(trail.services, "tutor", module, raising=False)
    monkeypatch.setattr(module, "ask", ask, raising=False)
    return calls


async def _thread(client: httpx.AsyncClient, user: TestUser, scope: dict[str, str]) -> str:
    resp = await client.post(THREADS, headers=user.headers, json={"scope": scope})
    assert resp.status_code == 201, resp.text
    return str(resp.json()["id"])


# ---------------------------------------------------------------------------------- threads
async def test_create_thread_all_scope(api_client: httpx.AsyncClient, user_a: TestUser) -> None:
    resp = await api_client.post(THREADS, headers=user_a.headers, json={"scope": {"type": "all"}})
    assert resp.status_code == 201
    body = resp.json()
    assert body["scope"] == {"type": "all"}
    assert body["title"] is None
    assert set(body) == {"id", "title", "scope", "created_at"}


async def test_create_thread_source_and_concept_scope(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    source = Source(
        user_id=user_a.id,
        kind=SourceKind.TEXT_NOTE,
        title="S",
        raw_text="x",
        status=SourceStatus.READY,
    )
    concept = Concept(
        user_id=user_a.id, name="C", normalized_name="c", definition="d", importance=3
    )
    db_session.add_all([source, concept])
    await db_session.flush()
    for scope in (
        {"type": "source", "id": str(source.id)},
        {"type": "concept", "id": str(concept.id)},
    ):
        resp = await api_client.post(THREADS, headers=user_a.headers, json={"scope": scope})
        assert resp.status_code == 201
        assert resp.json()["scope"] == scope


async def test_scope_target_missing_merged_or_deleted_is_404(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser
) -> None:
    unknown = {"type": "source", "id": str(uuid.uuid4())}
    assert (
        await api_client.post(THREADS, headers=user_a.headers, json={"scope": unknown})
    ).status_code == 404
    for status in (ConceptStatus.MERGED, ConceptStatus.DELETED):
        concept = Concept(
            user_id=user_a.id,
            name=f"C {status}",
            normalized_name=f"c {status}",
            definition="d",
            importance=3,
            status=status,
        )
        db_session.add(concept)
        await db_session.flush()
        resp = await api_client.post(
            THREADS,
            headers=user_a.headers,
            json={"scope": {"type": "concept", "id": str(concept.id)}},
        )
        assert resp.status_code == 404
        assert resp.json()["error"]["code"] == "not_found"


async def test_bad_scope_is_422(api_client: httpx.AsyncClient, user_a: TestUser) -> None:
    for scope in ({"type": "nope"}, {"type": "source"}, {"type": "source", "id": "x"}):
        resp = await api_client.post(THREADS, headers=user_a.headers, json={"scope": scope})
        assert resp.status_code == 422
        assert resp.json()["error"]["code"] == "validation_error"


async def test_cross_tenant_scope_is_404(
    api_client: httpx.AsyncClient, db_session: AsyncSession, user_a: TestUser, user_b: TestUser
) -> None:
    source = Source(
        user_id=user_a.id,
        kind=SourceKind.TEXT_NOTE,
        title="S",
        raw_text="x",
        status=SourceStatus.READY,
    )
    concept = Concept(
        user_id=user_a.id, name="C", normalized_name="c", definition="d", importance=3
    )
    db_session.add_all([source, concept])
    await db_session.flush()
    for scope in (
        {"type": "source", "id": str(source.id)},
        {"type": "concept", "id": str(concept.id)},
    ):
        resp = await api_client.post(THREADS, headers=user_b.headers, json={"scope": scope})
        assert resp.status_code == 404
    assert (await api_client.get(THREADS, headers=user_b.headers)).json() == {"items": []}


async def test_list_threads_newest_first_and_get_detail(
    api_client: httpx.AsyncClient, user_a: TestUser
) -> None:
    first = await _thread(api_client, user_a, {"type": "all"})
    second = await _thread(api_client, user_a, {"type": "all"})
    items = (await api_client.get(THREADS, headers=user_a.headers)).json()["items"]
    assert [i["id"] for i in items] == [second, first]
    detail = (await api_client.get(f"{THREADS}/{first}", headers=user_a.headers)).json()
    assert detail["thread"]["id"] == first
    assert detail["messages"] == []


# ---------------------------------------------------------------------------------- messages
async def test_question_validation(
    api_client: httpx.AsyncClient, user_a: TestUser, fake_ask: list[str]
) -> None:
    tid = await _thread(api_client, user_a, {"type": "all"})
    url = f"{THREADS}/{tid}/messages"
    for bad in ("", "   \n\t ", "x" * 1001, "  " + "x" * 1001):
        resp = await api_client.post(url, headers=user_a.headers, json={"question": bad})
        assert resp.status_code == 422, bad[:5]
        assert resp.json()["error"]["code"] == "validation_error"
    ok = await api_client.post(url, headers=user_a.headers, json={"question": "x" * 1000})
    assert ok.status_code == 200
    padded = await api_client.post(url, headers=user_a.headers, json={"question": "  hi  "})
    assert padded.status_code == 200
    assert fake_ask == ["x" * 1000, "hi"]


async def test_message_persists_user_then_assistant(
    api_client: httpx.AsyncClient, user_a: TestUser, fake_ask: list[str]
) -> None:
    tid = await _thread(api_client, user_a, {"type": "all"})
    resp = await api_client.post(
        f"{THREADS}/{tid}/messages", headers=user_a.headers, json={"question": "What beats?"}
    )
    assert resp.status_code == 200
    out = resp.json()
    assert out["role"] == "assistant"
    assert out["grounded"] is True
    assert out["partial"] is False
    detail = (await api_client.get(f"{THREADS}/{tid}", headers=user_a.headers)).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert detail["messages"][0]["content"] == "What beats?"
    assert detail["messages"][1]["id"] == out["id"]


async def test_daily_limit_429_on_question_n_plus_1(
    app: FastAPI,
    api_client: httpx.AsyncClient,
    user_a: TestUser,
    user_b: TestUser,
    fake_ask: list[str],
) -> None:
    app.state.settings = app.state.settings.model_copy(update={"limit_tutor_day": 2})
    tid = await _thread(api_client, user_a, {"type": "all"})
    url = f"{THREADS}/{tid}/messages"
    for _ in range(2):
        assert (
            await api_client.post(url, headers=user_a.headers, json={"question": "q"})
        ).status_code == 200
    resp = await api_client.post(url, headers=user_a.headers, json={"question": "q"})
    assert resp.status_code == 429
    assert resp.json()["error"]["code"] == "rate_limited"
    assert int(resp.headers["Retry-After"]) >= 1
    assert len(fake_ask) == 2  # the LLM path was not reached
    # The limit is per user.
    other = await _thread(api_client, user_b, {"type": "all"})
    ok = await api_client.post(
        f"{THREADS}/{other}/messages", headers=user_b.headers, json={"question": "q"}
    )
    assert ok.status_code == 200


async def test_zero_budget_is_503_and_persists_nothing(
    app: FastAPI,
    api_client: httpx.AsyncClient,
    db_session: AsyncSession,
    user_a: TestUser,
    fake_ask: list[str],
) -> None:
    app.state.settings = app.state.settings.model_copy(update={"llm_daily_budget_usd": 0})
    tid = await _thread(api_client, user_a, {"type": "all"})
    resp = await api_client.post(
        f"{THREADS}/{tid}/messages", headers=user_a.headers, json={"question": "q"}
    )
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "ai_unavailable"
    assert fake_ask == []
    count = await db_session.scalar(
        select(func.count()).select_from(TutorMessage).where(TutorMessage.user_id == user_a.id)
    )
    assert count == 0


async def test_positive_budget_with_no_spend_allows(
    api_client: httpx.AsyncClient, user_a: TestUser, fake_ask: list[str]
) -> None:
    tid = await _thread(api_client, user_a, {"type": "all"})
    resp = await api_client.post(
        f"{THREADS}/{tid}/messages", headers=user_a.headers, json={"question": "q"}
    )
    assert resp.status_code == 200


async def test_budget_counts_only_todays_spend(app: FastAPI, db_session: AsyncSession) -> None:
    import datetime as dt
    from decimal import Decimal

    from trail.db.models import LlmCall
    from trail.errors import AppError
    from trail.services.limits import check_global_budget

    settings = app.state.settings.model_copy(update={"llm_daily_budget_usd": 1})
    now = dt.datetime(2026, 5, 2, 12, tzinfo=dt.UTC)
    for created, cost in ((dt.datetime(2026, 5, 1, 23, tzinfo=dt.UTC), "9"), (now, "0.5")):
        db_session.add(
            LlmCall(
                purpose="tutor",
                provider="x",
                model="m",
                prompt_version="v1",
                ok=True,
                cost_usd_est=Decimal(cost),
                created_at=created,
            )
        )
    await db_session.flush()
    await check_global_budget(db_session, settings, now=now)  # 0.5 < 1: allowed
    db_session.add(
        LlmCall(
            purpose="tutor",
            provider="x",
            model="m",
            prompt_version="v1",
            ok=True,
            cost_usd_est=Decimal("0.5"),
            created_at=now,
        )
    )
    await db_session.flush()
    with pytest.raises(AppError) as exc:
        await check_global_budget(db_session, settings, now=now)
    assert exc.value.status_code == 503
    assert exc.value.code == "ai_unavailable"


async def test_foreign_thread_messages_are_404_and_not_counted(
    api_client: httpx.AsyncClient,
    db_session: AsyncSession,
    user_a: TestUser,
    user_b: TestUser,
    fake_ask: list[str],
) -> None:
    tid = await _thread(api_client, user_a, {"type": "all"})
    resp = await api_client.post(
        f"{THREADS}/{tid}/messages", headers=user_b.headers, json={"question": "q"}
    )
    assert resp.status_code == 404
    assert fake_ask == []
    from trail.db.models import UsageDaily

    used = await db_session.scalar(
        select(func.count()).select_from(UsageDaily).where(UsageDaily.user_id == user_b.id)
    )
    assert used == 0


async def test_real_service_empty_library_persists_user_then_assistant(
    api_client: httpx.AsyncClient, user_a: TestUser
) -> None:
    """No ``fake_ask``: the real service with fake AI and nothing to retrieve."""
    tid = await _thread(api_client, user_a, {"type": "all"})
    resp = await api_client.post(
        f"{THREADS}/{tid}/messages", headers=user_a.headers, json={"question": "What is FSRS?"}
    )
    assert resp.status_code == 200, resp.text
    out = resp.json()
    assert out["role"] == "assistant"
    assert out["grounded"] is False
    detail = (await api_client.get(f"{THREADS}/{tid}", headers=user_a.headers)).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert detail["thread"]["title"] == "What is FSRS?"
