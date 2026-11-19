"""services.tutor.ask with the fake providers on a real database."""

from __future__ import annotations

import datetime as dt
import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import TestUser
from tests.tutor.conftest import SeedFn
from trail.ai.guards import NOT_IN_SOURCES_TEXT, REFUSAL_SENTENCE
from trail.ai.providers.base import GroundedRaw, LLMProviderError, RawCitation, RawTextBlock
from trail.ai.providers.fake import FakeEmbeddingProvider, FakeLLMProvider
from trail.config import Settings
from trail.db.models import LlmCall, TutorMessage, TutorThread, UsageDaily
from trail.db.session import SessionFactory
from trail.errors import AppError, NotFoundError
from trail.services.tutor import ask

CATS = "Cats sleep for most of the day and nap in sunny spots near windows."
ROCKS = "Granite is an igneous rock that forms from slowly cooling magma underground."


def _raw(*blocks: RawTextBlock) -> GroundedRaw:
    return GroundedRaw(list(blocks), "m", 10, 5, 0, 1, "end_turn")


async def _thread(db: AsyncSession, user: TestUser, scope: dict | None = None) -> uuid.UUID:
    thread = TutorThread(user_id=user.id, scope=scope or {"type": "all"})
    db.add(thread)
    await db.flush()
    return thread.id


async def _messages(db: AsyncSession, thread_id: uuid.UUID) -> list[TutorMessage]:
    rows = await db.execute(
        select(TutorMessage)
        .where(TutorMessage.thread_id == thread_id)
        .order_by(TutorMessage.created_at)
    )
    return list(rows.scalars())


async def test_grounded_answer_is_persisted_in_one_go(
    db_session: AsyncSession,
    session_factory: SessionFactory,
    settings: Settings,
    user_a: TestUser,
    embedder: FakeEmbeddingProvider,
    seed_source: SeedFn,
) -> None:
    _, chunks = await seed_source(user_a.id, "Pets", [CATS, ROCKS])
    thread_id = await _thread(db_session, user_a)
    llm = FakeLLMProvider()
    out = await ask(
        session_factory,
        llm,
        embedder,
        settings,
        user_id=user_a.id,
        thread_id=thread_id,
        question=CATS,
    )
    assert out.role == "assistant"
    assert out.grounded
    assert not out.partial
    cite = out.segments[0].citations[0]  # type: ignore[index]
    assert cite.n == 1
    assert cite.chunk_id == chunks[0].id
    assert cite.source_title == "Pets"
    assert cite.cited_text in CATS
    rows = await _messages(db_session, thread_id)
    assert [r.role for r in rows] == ["user", "assistant"]
    assistant = rows[1]
    assert assistant.grounded is True
    assert assistant.partial is False
    assert assistant.retrieved[0]["chunk_id"] == str(chunks[0].id)  # type: ignore[index]
    assert set(assistant.retrieved[0]) == {"chunk_id", "score", "rank"}  # type: ignore[index]
    thread = await db_session.get(TutorThread, thread_id)
    assert thread is not None
    assert thread.title == CATS[:80]
    call = llm.grounded_calls[0]
    assert call["model"] == settings.llm_model_smart
    assert call["max_tokens"] == 600
    assert call["results"][0].source == f"chunk:{chunks[0].id}"
    assert call["results"][0].title == "Pets · part 1"
    # llm_calls: one embed_question and one tutor row, both with prompt versions.
    calls = (
        (await db_session.execute(select(LlmCall).where(LlmCall.user_id == user_a.id)))
        .scalars()
        .all()
    )
    by_purpose = {c.purpose: c for c in calls}
    assert by_purpose["tutor"].prompt_version == "tutor/v3"
    assert by_purpose["tutor"].ok
    assert by_purpose["embed_question"].ok


async def test_history_is_plain_text_of_last_turns(
    db_session: AsyncSession,
    session_factory: SessionFactory,
    settings: Settings,
    user_a: TestUser,
    embedder: FakeEmbeddingProvider,
    seed_source: SeedFn,
) -> None:
    await seed_source(user_a.id, "Pets", [CATS, ROCKS])
    thread_id = await _thread(db_session, user_a)
    llm = FakeLLMProvider()
    for q in (CATS, ROCKS):
        await ask(
            session_factory,
            llm,
            embedder,
            settings,
            user_id=user_a.id,
            thread_id=thread_id,
            question=q,
        )
    assert llm.grounded_calls[0]["history"] == []
    history = llm.grounded_calls[1]["history"]
    assert [h["role"] for h in history] == ["user", "assistant"]
    assert all(isinstance(h["content"], str) for h in history)


async def test_below_relevance_floor_skips_the_llm(
    db_session: AsyncSession,
    session_factory: SessionFactory,
    settings: Settings,
    user_a: TestUser,
    embedder: FakeEmbeddingProvider,
    seed_source: SeedFn,
) -> None:
    await seed_source(user_a.id, "Pets", [CATS])
    thread_id = await _thread(db_session, user_a)
    llm = FakeLLMProvider()
    out = await ask(
        session_factory,
        llm,
        embedder,
        settings,
        user_id=user_a.id,
        thread_id=thread_id,
        question="What is the capital of Australia?",
    )
    assert llm.grounded_calls == []
    assert out.grounded is False
    assert out.content == NOT_IN_SOURCES_TEXT
    rows = await _messages(db_session, thread_id)
    assert [r.role for r in rows] == ["user", "assistant"]
    assert rows[1].grounded is False


async def test_provider_error_is_503_and_stores_nothing(
    db_session: AsyncSession,
    session_factory: SessionFactory,
    settings: Settings,
    user_a: TestUser,
    embedder: FakeEmbeddingProvider,
    seed_source: SeedFn,
) -> None:
    await seed_source(user_a.id, "Pets", [CATS])
    thread_id = await _thread(db_session, user_a)
    llm = FakeLLMProvider()
    llm.queue_grounded(LLMProviderError("llm_timeout", retryable=True))
    with pytest.raises(AppError) as exc:
        await ask(
            session_factory,
            llm,
            embedder,
            settings,
            user_id=user_a.id,
            thread_id=thread_id,
            question=CATS,
        )
    assert exc.value.code == "ai_unavailable"
    assert exc.value.status_code == 503
    assert await _messages(db_session, thread_id) == []
    err = (
        await db_session.execute(
            select(LlmCall).where(LlmCall.user_id == user_a.id, LlmCall.purpose == "tutor")
        )
    ).scalar_one()
    assert err.ok is False
    assert err.error == "llm_timeout"


@pytest.mark.parametrize("kind", ["forged_uuid", "foreign_uuid", "wrong_index", "no_citation"])
async def test_forged_or_missing_citations_never_reach_the_user(
    kind: str,
    db_session: AsyncSession,
    session_factory: SessionFactory,
    settings: Settings,
    user_a: TestUser,
    embedder: FakeEmbeddingProvider,
    seed_source: SeedFn,
) -> None:
    _, chunks = await seed_source(user_a.id, "Pets", [CATS])
    thread_id = await _thread(db_session, user_a)
    cite = {
        "forged_uuid": RawCitation(0, f"chunk:{uuid.uuid4()}", CATS),
        "foreign_uuid": RawCitation(0, f"chunk:{uuid.uuid4()}", CATS),
        "wrong_index": RawCitation(5, f"chunk:{chunks[0].id}", CATS),
    }.get(kind)
    llm = FakeLLMProvider()
    llm.queue_grounded(_raw(RawTextBlock("Cats are secretly dogs.", [cite] if cite else [])))
    out = await ask(
        session_factory,
        llm,
        embedder,
        settings,
        user_id=user_a.id,
        thread_id=thread_id,
        question=CATS,
    )
    assert out.content == NOT_IN_SOURCES_TEXT
    assert out.grounded is False
    assert "secretly" not in "".join(s.text for s in out.segments or [])
    stored = (await _messages(db_session, thread_id))[1]
    assert "secretly" not in stored.content
    assert "secretly" not in str(stored.segments)


async def test_refusal_is_kept_as_is(
    db_session: AsyncSession,
    session_factory: SessionFactory,
    settings: Settings,
    user_a: TestUser,
    embedder: FakeEmbeddingProvider,
    seed_source: SeedFn,
) -> None:
    await seed_source(user_a.id, "Pets", [CATS])
    thread_id = await _thread(db_session, user_a)
    llm = FakeLLMProvider()
    llm.queue_grounded(_raw(RawTextBlock(REFUSAL_SENTENCE, [])))
    out = await ask(
        session_factory,
        llm,
        embedder,
        settings,
        user_id=user_a.id,
        thread_id=thread_id,
        question=CATS,
    )
    assert out.content == REFUSAL_SENTENCE
    assert out.grounded is False


async def test_foreign_thread_is_not_found(
    db_session: AsyncSession,
    session_factory: SessionFactory,
    settings: Settings,
    user_a: TestUser,
    user_b: TestUser,
    embedder: FakeEmbeddingProvider,
) -> None:
    thread_id = await _thread(db_session, user_a)
    llm = FakeLLMProvider()
    with pytest.raises(NotFoundError):
        await ask(
            session_factory,
            llm,
            embedder,
            settings,
            user_id=user_b.id,
            thread_id=thread_id,
            question="hi",
        )
    assert llm.grounded_calls == []
    assert embedder.calls == []


async def test_enforce_limits_quota_and_budget(
    db_session: AsyncSession,
    session_factory: SessionFactory,
    settings: Settings,
    user_a: TestUser,
    embedder: FakeEmbeddingProvider,
    seed_source: SeedFn,
) -> None:
    await seed_source(user_a.id, "Pets", [CATS])
    thread_id = await _thread(db_session, user_a)
    llm = FakeLLMProvider()
    tight = settings.model_copy(update={"limit_tutor_day": 1})
    await ask(
        session_factory,
        llm,
        embedder,
        tight,
        user_id=user_a.id,
        thread_id=thread_id,
        question=CATS,
        enforce_limits=True,
    )
    with pytest.raises(AppError) as exc:
        await ask(
            session_factory,
            llm,
            embedder,
            tight,
            user_id=user_a.id,
            thread_id=thread_id,
            question=CATS,
            enforce_limits=True,
        )
    assert exc.value.status_code == 429
    assert exc.value.code == "rate_limited"
    assert len(llm.grounded_calls) == 1  # the over-limit question never reached the model
    used = await db_session.scalar(
        select(func.sum(UsageDaily.tutor_questions)).where(UsageDaily.user_id == user_a.id)
    )
    assert used == 2  # counted, never refunded
    zero = settings.model_copy(update={"llm_daily_budget_usd": 0})
    with pytest.raises(AppError) as exc2:
        await ask(
            session_factory,
            llm,
            embedder,
            zero,
            user_id=user_a.id,
            thread_id=thread_id,
            question=CATS,
            enforce_limits=True,
        )
    assert exc2.value.status_code == 503
    assert exc2.value.code == "ai_unavailable"


async def test_user_b_never_retrieves_user_a_chunks(
    db_session: AsyncSession,
    session_factory: SessionFactory,
    settings: Settings,
    user_a: TestUser,
    user_b: TestUser,
    embedder: FakeEmbeddingProvider,
    seed_source: SeedFn,
) -> None:
    """AC5.6: two users, different fixtures; assert on the retrieved chunk ids."""
    _, a_chunks = await seed_source(user_a.id, "A cats", [CATS, "Cats purr when content."])
    _, b_chunks = await seed_source(user_b.id, "B rocks", [ROCKS])
    ta, tb = await _thread(db_session, user_a), await _thread(db_session, user_b)
    llm = FakeLLMProvider()
    a_ids = {str(c.id) for c in a_chunks}
    b_ids = {str(c.id) for c in b_chunks}
    for question in (CATS, ROCKS, "cats granite purr"):
        a = await ask(
            session_factory,
            llm,
            embedder,
            settings,
            user_id=user_a.id,
            thread_id=ta,
            question=question,
        )
        b = await ask(
            session_factory,
            llm,
            embedder,
            settings,
            user_id=user_b.id,
            thread_id=tb,
            question=question,
        )
        a_row = (await _messages(db_session, ta))[-1]
        b_row = (await _messages(db_session, tb))[-1]
        assert {r["chunk_id"] for r in a_row.retrieved} <= a_ids  # type: ignore[union-attr]
        assert {r["chunk_id"] for r in b_row.retrieved} <= b_ids  # type: ignore[union-attr]
        for seg in b.segments or []:
            assert all(str(c.chunk_id) in b_ids for c in seg.citations)
        for seg in a.segments or []:
            assert all(str(c.chunk_id) in a_ids for c in seg.citations)
    for call in llm.grounded_calls:
        sources = {r.source.removeprefix("chunk:") for r in call["results"]}
        assert sources <= a_ids or sources <= b_ids


async def test_model_refusal_is_not_in_sources_not_a_503(
    db_session: AsyncSession,
    session_factory: SessionFactory,
    settings: Settings,
    user_a: TestUser,
    embedder: FakeEmbeddingProvider,
    seed_source: SeedFn,
) -> None:
    await seed_source(user_a.id, "Pets", [CATS])
    thread_id = await _thread(db_session, user_a)
    llm = FakeLLMProvider()
    llm.queue_grounded(LLMProviderError("llm_refused"))
    out = await ask(
        session_factory,
        llm,
        embedder,
        settings,
        user_id=user_a.id,
        thread_id=thread_id,
        question=CATS,
    )
    assert out.content == NOT_IN_SOURCES_TEXT
    assert out.grounded is False
    assert [r.role for r in await _messages(db_session, thread_id)] == ["user", "assistant"]


async def _used(db: AsyncSession, user: TestUser) -> int:
    total = await db.scalar(
        select(func.coalesce(func.sum(UsageDaily.tutor_questions), 0)).where(
            UsageDaily.user_id == user.id
        )
    )
    return int(total or 0)


@pytest.mark.parametrize(
    ("code", "refunded"),
    [
        ("llm_timeout", True),
        ("llm_unavailable", True),
        ("llm_rate_limited", False),
        ("llm_auth", False),
    ],
)
async def test_quota_refund_only_for_timeouts_and_5xx(
    code: str,
    refunded: bool,
    db_session: AsyncSession,
    session_factory: SessionFactory,
    settings: Settings,
    user_a: TestUser,
    embedder: FakeEmbeddingProvider,
    seed_source: SeedFn,
) -> None:
    await seed_source(user_a.id, "Pets", [CATS])
    thread_id = await _thread(db_session, user_a)
    llm = FakeLLMProvider()
    llm.queue_grounded(LLMProviderError(code))
    with pytest.raises(AppError):
        await ask(
            session_factory,
            llm,
            embedder,
            settings,
            user_id=user_a.id,
            thread_id=thread_id,
            question=CATS,
            enforce_limits=True,
        )
    assert await _used(db_session, user_a) == (0 if refunded else 1)


async def test_unknown_model_id_is_still_priced_and_counts_toward_budget(
    db_session: AsyncSession,
    session_factory: SessionFactory,
    settings: Settings,
    user_a: TestUser,
    embedder: FakeEmbeddingProvider,
    seed_source: SeedFn,
) -> None:
    from trail.db.repositories.sources import UsageRepository

    _, chunks = await seed_source(user_a.id, "Pets", [CATS])
    thread_id = await _thread(db_session, user_a)
    llm = FakeLLMProvider()
    # Anthropic-style provider (not fake) reporting an unlisted snapshot id.
    llm.provider_name = "anthropic"  # type: ignore[misc]
    llm.queue_grounded(
        GroundedRaw(
            [RawTextBlock(CATS, [RawCitation(0, f"chunk:{chunks[0].id}", CATS)])],
            "claude-unlisted-snapshot-9",
            1000,
            500,
            0,
            1,
            "end_turn",
        )
    )
    await ask(
        session_factory,
        llm,
        embedder,
        settings,
        user_id=user_a.id,
        thread_id=thread_id,
        question=CATS,
    )
    row = (
        await db_session.execute(
            select(LlmCall).where(LlmCall.user_id == user_a.id, LlmCall.purpose == "tutor")
        )
    ).scalar_one()
    assert row.cost_usd_est is not None
    assert float(row.cost_usd_est) > 0
    # Even a NULL-cost row with tokens counts toward spend.
    row.cost_usd_est = None
    await db_session.flush()
    since = dt.datetime.now(dt.UTC) - dt.timedelta(days=1)
    assert await UsageRepository(db_session).llm_spend_since(since) > 0


async def test_source_title_is_sanitized_for_the_model(
    db_session: AsyncSession,
    session_factory: SessionFactory,
    settings: Settings,
    user_a: TestUser,
    embedder: FakeEmbeddingProvider,
    seed_source: SeedFn,
) -> None:
    await seed_source(user_a.id, "Bad\x01title\n" + "x" * 500, [CATS])
    thread_id = await _thread(db_session, user_a)
    llm = FakeLLMProvider()
    await ask(
        session_factory,
        llm,
        embedder,
        settings,
        user_id=user_a.id,
        thread_id=thread_id,
        question=CATS,
    )
    title = llm.grounded_calls[0]["results"][0].title
    assert "\x01" not in title
    assert "\n" not in title
    assert len(title) < 140


async def test_hung_question_embedding_is_503_within_its_own_cap(
    db_session: AsyncSession,
    session_factory: SessionFactory,
    settings: Settings,
    user_a: TestUser,
    embedder: FakeEmbeddingProvider,
    seed_source: SeedFn,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Embedding + retrieval + LLM share one budget, so a hung embedder cannot push the request
    past API Gateway's 30 s."""
    import asyncio

    import trail.services.tutor as tutor

    await seed_source(user_a.id, "Pets", [CATS])
    thread_id = await _thread(db_session, user_a)

    async def hang(_texts: list[str]) -> object:
        await asyncio.sleep(30)

    monkeypatch.setattr(embedder, "embed", hang)
    monkeypatch.setattr(tutor, "EMBED_DEADLINE_S", 0.05)
    with pytest.raises(AppError) as exc:
        await ask(
            session_factory,
            FakeLLMProvider(),
            embedder,
            settings,
            user_id=user_a.id,
            thread_id=thread_id,
            question=CATS,
        )
    assert exc.value.code == "ai_unavailable"
    assert await _messages(db_session, thread_id) == []
