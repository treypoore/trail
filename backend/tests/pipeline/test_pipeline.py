"""Ingestion pipeline end to end, in-process: service → app.jobs → worker → pipeline.

Single DB connection per test (the conftest outer transaction), so SKIP LOCKED is exercised
only on one connection. AI is the deterministic FakeEmbeddingProvider; no network is used.
"""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from trail.ai.call_log import EMBED_PURPOSE
from trail.ai.providers.base import EmbeddingProviderError, EmbeddingResult
from trail.ai.providers.fake import FakeEmbeddingProvider
from trail.api.schemas.sources import SourceCreate, SourcePatch
from trail.config import Settings
from trail.db.models import Chunk, Job, JobStatus, LlmCall, Source, SourceStatus
from trail.db.repositories.jobs import JobRepository
from trail.db.repositories.users import UserRepository
from trail.db.session import SessionFactory
from trail.pipeline import run as run_mod
from trail.pipeline import youtube
from trail.pipeline.fetch import FetchResult, fetch_url
from trail.queue.base import INGEST_SOURCE, enqueue_job
from trail.queue.postgres import PostgresJobQueue, claim_next_job, requeue_stale_jobs
from trail.services import sources as source_service
from trail.worker.handlers import WorkerDeps, execute_job

from ..conftest import TestUser

FIXTURES = Path(__file__).resolve().parents[3] / "evals" / "fixtures"
FIXTURE_01 = (FIXTURES / "01_article_forgetting_curve.md").read_text(encoding="utf-8")
FIXTURE_02 = (FIXTURES / "02_transcript_retrieval_practice.md").read_text(encoding="utf-8")


class Killed(BaseException):
    """Simulates the worker process dying mid-job."""


# ---------------------------------------------------------------------------------- helpers
@pytest.fixture
def deps(
    settings: Settings, session_factory: SessionFactory, fake_embedder: FakeEmbeddingProvider
) -> WorkerDeps:
    async def no_network(url: str) -> FetchResult:
        raise AssertionError(f"unexpected fetch of {url}")

    return WorkerDeps(
        settings=settings,
        session_factory=session_factory,
        embedder=fake_embedder,
        fetcher=no_network,
    )


async def drain(deps: WorkerDeps, limit: int = 10) -> list[str]:
    outcomes: list[str] = []
    for _ in range(limit):
        job = await claim_next_job(deps.session_factory)
        if job is None:
            break
        outcomes.append(await execute_job(job, deps))
    return outcomes


@dataclass(frozen=True)
class Created:
    """Plain values captured at creation (ORM objects expire on the worker's rollback)."""

    source_id: uuid.UUID
    job_id: uuid.UUID | None
    duplicate: bool
    title: str | None


async def create(session: AsyncSession, settings: Settings, user: TestUser, **body: Any) -> Created:
    result = await source_service.create_source(
        session, PostgresJobQueue(), settings, user.id, SourceCreate.model_validate(body)
    )
    return Created(result.source.id, result.job_id, result.duplicate, result.source.title)


async def reload(session: AsyncSession, source_id: uuid.UUID) -> Source:
    source = await session.get(Source, source_id, populate_existing=True)
    assert source is not None
    return source


async def chunk_stats(session: AsyncSession, source_id: uuid.UUID) -> tuple[int, int]:
    total = await session.scalar(select(func.count()).where(Chunk.source_id == source_id))
    nulls = await session.scalar(
        select(func.count()).where(Chunk.source_id == source_id, Chunk.embedding.is_(None))
    )
    return int(total or 0), int(nulls or 0)


async def llm_call_count(session: AsyncSession, user_id: uuid.UUID) -> int:
    """Chunk-embedding calls only (Phase 3 mapping adds concept_extract/embed_concepts rows)."""
    stmt = select(func.count()).where(LlmCall.user_id == user_id, LlmCall.purpose == EMBED_PURPOSE)
    return int(await session.scalar(stmt) or 0)


def html_fetcher(
    html: str, calls: list[str] | None = None
) -> Callable[[str], Awaitable[FetchResult]]:
    async def fetch(url: str) -> FetchResult:
        if calls is not None:
            calls.append(url)
        return FetchResult(
            url=url, status_code=200, content_type="text/html", charset="utf-8", body=html.encode()
        )

    return fetch


ARTICLE_HTML = (
    "<html><head><title>Why We Forget</title><meta name='author' content='Hermann Ebbinghaus'>"
    "</head><body><article><h1>Why We Forget</h1>"
    + "".join(f"<p>{para}</p>" for para in FIXTURE_01.split("\n\n") if para.strip())
    + "</article></body></html>"
)


# -------------------------------------------------------------------------------- AC2.1
async def test_ac21_text_note_walks_to_ready_with_embedded_chunks(
    db_session: AsyncSession,
    settings: Settings,
    user_a: TestUser,
    deps: WorkerDeps,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[str] = []
    original_update = run_mod.SourceRepository.update

    async def spy(self: Any, user_id: uuid.UUID, source_id: uuid.UUID, **values: Any) -> Any:
        if "status" in values:
            seen.append(values["status"].value)
        return await original_update(self, user_id, source_id, **values)

    monkeypatch.setattr(run_mod.SourceRepository, "update", spy)

    created = await create(db_session, settings, user_a, kind="text_note", text=FIXTURE_01)
    assert created.job_id is not None
    assert await drain(deps) == ["succeeded"]

    source = await reload(db_session, created.source_id)
    assert source.status == SourceStatus.READY
    assert source.processed_at is not None
    assert source.title  # derived from the first line
    assert source.content_hash
    assert seen == ["extracting", "chunking", "embedding", "mapping", "generating_cards", "ready"]
    total, nulls = await chunk_stats(db_session, source.id)
    assert total > 0
    assert nulls == 0
    job = await db_session.get(Job, created.job_id)
    assert job is not None
    assert job.status == JobStatus.SUCCEEDED
    calls = (
        (await db_session.execute(select(LlmCall).where(LlmCall.user_id == user_a.id)))
        .scalars()
        .all()
    )
    assert [c.purpose for c in calls if c.purpose == EMBED_PURPOSE] == [EMBED_PURPOSE]
    calls = [c for c in calls if c.purpose == EMBED_PURPOSE]
    assert calls[0].ok
    assert calls[0].job_id == created.job_id
    assert calls[0].provider == "fake"


async def test_chunk_offsets_round_trip_to_stored_text(
    db_session: AsyncSession, settings: Settings, user_a: TestUser, deps: WorkerDeps
) -> None:
    created = await create(db_session, settings, user_a, kind="transcript", text=FIXTURE_02)
    await drain(deps)
    source = await reload(db_session, created.source_id)
    assert source.raw_text is not None
    chunks = (
        (await db_session.execute(select(Chunk).where(Chunk.source_id == source.id)))
        .scalars()
        .all()
    )
    for chunk in chunks:
        assert source.raw_text[chunk.start_char : chunk.end_char] == chunk.text


# -------------------------------------------------------------------------------- AC2.5
async def _clean_chunk_count(
    db_session: AsyncSession, settings: Settings, user: TestUser, deps: WorkerDeps, body: str
) -> int:
    created = await create(db_session, settings, user, kind="text_note", text=body)
    await drain(deps)
    return (await chunk_stats(db_session, created.source_id))[0]


@pytest.mark.parametrize("kill_at", ["embedding", "after_embedding"])
async def test_ac25_killed_worker_resumes_without_duplicates(
    db_session: AsyncSession,
    settings: Settings,
    user_a: TestUser,
    user_b: TestUser,
    deps: WorkerDeps,
    fake_embedder: FakeEmbeddingProvider,
    monkeypatch: pytest.MonkeyPatch,
    kill_at: str,
) -> None:
    clean_count = await _clean_chunk_count(db_session, settings, user_b, deps, FIXTURE_01)

    created = await create(db_session, settings, user_a, kind="text_note", text=FIXTURE_01)
    if kill_at == "embedding":

        async def die(texts: list[str]) -> EmbeddingResult:
            raise Killed

        monkeypatch.setattr(fake_embedder, "embed", die)
    else:

        async def die_mapping(ctx: Any) -> None:
            raise Killed

        monkeypatch.setattr(run_mod, "run_mapping", die_mapping)

    job = await claim_next_job(deps.session_factory)
    assert job is not None
    with pytest.raises(Killed):
        await execute_job(job, deps)
    monkeypatch.undo()

    stuck = await db_session.get(Job, created.job_id, populate_existing=True)
    assert stuck is not None
    assert stuck.status == JobStatus.RUNNING
    chunk_ids_before = set(
        (
            await db_session.execute(select(Chunk.id).where(Chunk.source_id == created.source_id))
        ).scalars()
    )
    assert len(chunk_ids_before) == clean_count

    # Restart: a fresh lease is not stolen; an expired one is re-queued and completes.
    assert await requeue_stale_jobs(deps.session_factory) == 0
    await db_session.execute(
        update(Job)
        .where(Job.id == created.job_id)
        .values(updated_at=func.now() - dt.timedelta(minutes=5))
    )
    assert await requeue_stale_jobs(deps.session_factory) == 1
    embeds_before = len(fake_embedder.calls)
    assert await drain(deps) == ["succeeded"]

    source = await reload(db_session, created.source_id)
    assert source.status == SourceStatus.READY
    total, nulls = await chunk_stats(db_session, source.id)
    assert (total, nulls) == (clean_count, 0)
    chunk_ids_after = set(
        (await db_session.execute(select(Chunk.id).where(Chunk.source_id == source.id))).scalars()
    )
    assert chunk_ids_after == chunk_ids_before  # chunks were reused, not re-inserted
    if kill_at == "after_embedding":
        # Chunks are not re-embedded: the only new calls are the concept embedding (mapping) and
        # the card-prompt embedding (card dedupe).
        new_calls = fake_embedder.calls[embeds_before:]
        assert len(new_calls) <= 2
        chunk_texts = set((await db_session.execute(select(Chunk.text))).scalars())
        assert not any(t in chunk_texts for call in new_calls for t in call)
        assert await llm_call_count(db_session, user_a.id) == 1


async def test_rerunning_a_finished_job_is_idempotent(
    db_session: AsyncSession, settings: Settings, user_a: TestUser, deps: WorkerDeps
) -> None:
    created = await create(db_session, settings, user_a, kind="text_note", text=FIXTURE_01)
    await drain(deps)
    before = await chunk_stats(db_session, created.source_id)
    job = await JobRepository(db_session).get(created.job_id)  # type: ignore[arg-type]
    assert job is not None
    assert await execute_job(job, deps) == "succeeded"  # e.g. an SQS redelivery
    assert await chunk_stats(db_session, created.source_id) == before
    assert await llm_call_count(db_session, user_a.id) == 1


# -------------------------------------------------------------------------------- AC2.6
async def test_ac26_duplicate_text_returns_existing_without_job(
    db_session: AsyncSession, settings: Settings, user_a: TestUser
) -> None:
    first = await create(db_session, settings, user_a, kind="text_note", text=FIXTURE_01)
    again = await create(
        db_session, settings, user_a, kind="text_note", text="  " + FIXTURE_01.replace("\n", "\n\n")
    )
    assert again.duplicate
    assert again.job_id is None
    assert again.source_id == first.source_id
    jobs = await db_session.scalar(select(func.count()).where(Job.user_id == user_a.id))
    assert jobs == 1


async def test_duplicate_found_at_extract_is_ready_and_points_at_original(
    db_session: AsyncSession, settings: Settings, user_a: TestUser, deps: WorkerDeps
) -> None:
    deps.fetcher = html_fetcher(ARTICLE_HTML)
    first = await create(
        db_session, settings, user_a, kind="article_url", url="https://a.example/1"
    )
    second = await create(
        db_session, settings, user_a, kind="article_url", url="https://b.example/2"
    )
    assert await drain(deps) == ["succeeded", "succeeded"]

    original = await reload(db_session, first.source_id)
    dup = await reload(db_session, second.source_id)
    assert original.status == SourceStatus.READY
    assert original.content_hash is not None
    assert dup.status == SourceStatus.READY
    assert dup.content_hash is None  # the partial unique index is never violated
    assert dup.status_detail is not None
    assert str(original.id) in dup.status_detail
    assert (await chunk_stats(db_session, dup.id))[0] == 0  # not reprocessed


# ------------------------------------------------------------------------------- articles
async def test_article_fetch_extracts_title_and_author(
    db_session: AsyncSession, settings: Settings, user_a: TestUser, deps: WorkerDeps
) -> None:
    calls: list[str] = []
    deps.fetcher = html_fetcher(ARTICLE_HTML, calls)
    created = await create(
        db_session, settings, user_a, kind="article_url", url="https://example.com/forgetting"
    )
    assert await drain(deps) == ["succeeded"]
    source = await reload(db_session, created.source_id)
    assert calls == ["https://example.com/forgetting"]
    assert source.status == SourceStatus.READY
    assert source.title == "Why We Forget"
    assert source.author == "Hermann Ebbinghaus"
    assert (await chunk_stats(db_session, source.id))[0] > 0


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/latest/meta-data/",
        "http://localhost:8000",
        "http://10.0.0.1",
    ],
)
async def test_ac23_blocked_url_fails_with_fetch_blocked_and_no_request(
    db_session: AsyncSession,
    settings: Settings,
    user_a: TestUser,
    deps: WorkerDeps,
    monkeypatch: pytest.MonkeyPatch,
    url: str,
) -> None:
    sent: list[object] = []

    async def guard(self: httpx.AsyncClient, request: httpx.Request, **kw: object) -> None:
        sent.append(request)
        raise AssertionError("network send attempted")

    monkeypatch.setattr(httpx.AsyncClient, "send", guard)
    deps.fetcher = None  # the real SSRF-guarded fetcher
    created = await create(db_session, settings, user_a, kind="article_url", url=url)
    assert await drain(deps) == ["failed"]
    source = await reload(db_session, created.source_id)
    assert source.status == SourceStatus.FAILED
    assert source.error_code == "fetch_blocked"
    assert source.status_detail == run_mod.failure_message("fetch_blocked")
    assert sent == []
    job = await db_session.get(Job, created.job_id, populate_existing=True)
    assert job is not None
    assert job.status == JobStatus.FAILED


async def test_ac23_redirect_to_private_chain_fails_with_fetch_blocked(
    db_session: AsyncSession, settings: Settings, user_a: TestUser, deps: WorkerDeps
) -> None:
    """AC2.3 end to end: public → public → 169.254.169.254 ends the source failed(fetch_blocked),
    and the private hop is never requested. DNS is faked; the transport records every request."""
    answers = {"start.example": "93.184.216.34", "hop.example": "93.184.216.35"}
    requested: list[str] = []

    async def resolver(host: str, port: int) -> list[str]:
        return [answers[host]]

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request.headers["host"])
        if request.headers["host"] == "start.example":
            return httpx.Response(302, headers={"location": "https://hop.example/next"})
        return httpx.Response(301, headers={"location": "http://169.254.169.254/latest/"})

    deps.fetcher = partial(fetch_url, resolver=resolver, transport=httpx.MockTransport(handler))
    created = await create(
        db_session, settings, user_a, kind="article_url", url="https://start.example/a"
    )
    assert await drain(deps) == ["failed"]
    source = await reload(db_session, created.source_id)
    assert source.status == SourceStatus.FAILED
    assert source.error_code == "fetch_blocked"
    assert requested == ["start.example", "hop.example"]
    assert await chunk_stats(db_session, source.id) == (0, 0)


async def test_short_page_fails_extract_empty(
    db_session: AsyncSession, settings: Settings, user_a: TestUser, deps: WorkerDeps
) -> None:
    deps.fetcher = html_fetcher("<html><body><p>Too short.</p></body></html>")
    created = await create(
        db_session, settings, user_a, kind="article_url", url="https://e.example/"
    )
    assert await drain(deps) == ["failed"]
    source = await reload(db_session, created.source_id)
    assert (source.status, source.error_code) == (SourceStatus.FAILED, "extract_empty")


# -------------------------------------------------------------------------------- YouTube
@pytest.mark.parametrize("enable_yt_fetch", [True, False])
async def test_ac24_youtube_needs_input_then_resumes_on_paste(
    db_session: AsyncSession,
    settings: Settings,
    user_a: TestUser,
    deps: WorkerDeps,
    monkeypatch: pytest.MonkeyPatch,
    enable_yt_fetch: bool,
) -> None:
    sent: list[object] = []

    async def guard(self: httpx.AsyncClient, request: httpx.Request, **kw: object) -> None:
        sent.append(request)
        raise AssertionError("network send attempted")

    monkeypatch.setattr(httpx.AsyncClient, "send", guard)
    fetches: list[str] = []
    deps.fetcher = html_fetcher("<html></html>", fetches)
    deps.settings = settings.model_copy(update={"enable_yt_fetch": enable_yt_fetch})

    created = await create(
        db_session, settings, user_a, kind="article_url", url="https://youtu.be/dQw4w9WgXcQ"
    )
    assert created.title == "YouTube video dQw4w9WgXcQ"
    assert await drain(deps) == ["succeeded"]
    source = await reload(db_session, created.source_id)
    assert source.status == SourceStatus.NEEDS_INPUT
    assert source.status_detail == youtube.NEEDS_INPUT_MESSAGE
    assert fetches == []
    assert sent == []  # no outbound request of any kind

    await source_service.patch_source(
        db_session,
        PostgresJobQueue(),
        user_a.id,
        source.id,
        SourcePatch(text="[00:00:01] HOST: " + FIXTURE_02),
    )
    jobs = await db_session.scalar(select(func.count()).where(Job.user_id == user_a.id))
    assert jobs == 1  # the job row was reset, not duplicated
    assert await drain(deps) == ["succeeded"]
    source = await reload(db_session, created.source_id)
    assert source.status == SourceStatus.READY
    assert source.title == "YouTube video dQw4w9WgXcQ"
    assert source.raw_text is not None
    assert "[00:00:01]" not in source.raw_text
    assert (await chunk_stats(db_session, source.id))[0] > 0
    assert fetches == []
    assert sent == []


# ----------------------------------------------------------------- deletion while running
async def test_source_deleted_mid_run_writes_nothing(
    db_session: AsyncSession,
    settings: Settings,
    user_a: TestUser,
    deps: WorkerDeps,
    fake_embedder: FakeEmbeddingProvider,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created = await create(db_session, settings, user_a, kind="text_note", text=FIXTURE_01)
    real_embed = fake_embedder.embed

    async def embed_then_delete(texts: list[str]) -> EmbeddingResult:
        result = await real_embed(texts)
        await source_service.delete_source(db_session, user_a.id, created.source_id)
        return result

    monkeypatch.setattr(fake_embedder, "embed", embed_then_delete)
    job = await claim_next_job(deps.session_factory)
    assert job is not None
    assert await execute_job(job, deps) == "succeeded"
    assert await db_session.get(Source, created.source_id, populate_existing=True) is None
    assert await llm_call_count(db_session, user_a.id) == 0


async def test_user_deleted_mid_run_writes_no_llm_calls(
    db_session: AsyncSession,
    settings: Settings,
    user_a: TestUser,
    deps: WorkerDeps,
    fake_embedder: FakeEmbeddingProvider,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created = await create(db_session, settings, user_a, kind="text_note", text=FIXTURE_01)
    real_embed = fake_embedder.embed

    async def embed_then_delete_user(texts: list[str]) -> EmbeddingResult:
        result = await real_embed(texts)
        await UserRepository(db_session).delete(user_a.id)
        await db_session.commit()
        return result

    monkeypatch.setattr(fake_embedder, "embed", embed_then_delete_user)
    job = await claim_next_job(deps.session_factory)
    assert job is not None
    await execute_job(job, deps)
    assert await llm_call_count(db_session, user_a.id) == 0
    assert await db_session.get(Source, created.source_id, populate_existing=True) is None


async def test_tombstoned_user_is_skipped(
    db_session: AsyncSession, settings: Settings, user_a: TestUser, deps: WorkerDeps
) -> None:
    created = await create(db_session, settings, user_a, kind="text_note", text=FIXTURE_01)
    await db_session.execute(
        text("INSERT INTO app.deleted_users (id) VALUES (:id)"), {"id": user_a.id}
    )
    assert await drain(deps) == ["succeeded"]
    source = await reload(db_session, created.source_id)
    assert source.status == SourceStatus.QUEUED
    assert (await chunk_stats(db_session, source.id))[0] == 0
    assert await llm_call_count(db_session, user_a.id) == 0


# ------------------------------------------------------------- retries, backoff, dead
async def test_transient_error_backs_off_then_dead_marks_source_failed(
    db_session: AsyncSession,
    settings: Settings,
    user_a: TestUser,
    deps: WorkerDeps,
    fake_embedder: FakeEmbeddingProvider,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def rate_limited(texts: list[str]) -> EmbeddingResult:
        raise EmbeddingProviderError("embed_rate_limited", "429", retryable=True)

    monkeypatch.setattr(fake_embedder, "embed", rate_limited)
    created = await create(db_session, settings, user_a, kind="text_note", text=FIXTURE_01)
    assert await drain(deps) == ["retry"]
    job = await db_session.get(Job, created.job_id, populate_existing=True)
    assert job is not None
    assert (job.status, job.attempts) == (JobStatus.QUEUED, 1)
    assert job.last_error == "embed_failed: RetryableJobError"
    delay = await db_session.scalar(
        select(func.extract("epoch", Job.run_after - func.now())).where(Job.id == created.job_id)
    )
    assert 55 <= float(delay) <= 61  # 30 s · 2^1
    assert await claim_next_job(deps.session_factory) is None  # not due yet

    for expected in ("retry", "dead"):
        await db_session.execute(
            update(Job).where(Job.id == created.job_id).values(run_after=func.now())
        )
        assert await drain(deps) == [expected]
    job = await db_session.get(Job, created.job_id, populate_existing=True)
    assert job is not None
    assert (job.status, job.attempts) == (JobStatus.DEAD, 3)
    source = await reload(db_session, created.source_id)
    assert (source.status, source.error_code) == (SourceStatus.FAILED, "embed_failed")
    failed_calls = await db_session.scalar(
        select(func.count()).where(LlmCall.user_id == user_a.id, LlmCall.ok.is_(False))
    )
    assert failed_calls == 3  # every failed provider call is logged


async def test_unexpected_exception_dead_is_internal_error(
    db_session: AsyncSession,
    settings: Settings,
    user_a: TestUser,
    deps: WorkerDeps,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def boom(ctx: Any) -> None:
        raise RuntimeError("secret detail that must not be stored")

    monkeypatch.setattr(run_mod, "run_mapping", boom)
    created = await create(db_session, settings, user_a, kind="text_note", text=FIXTURE_01)
    await db_session.execute(update(Job).where(Job.id == created.job_id).values(attempts=2))
    assert await drain(deps) == ["dead"]
    job = await db_session.get(Job, created.job_id, populate_existing=True)
    assert job is not None
    assert job.last_error == "internal_error: RuntimeError"
    source = await reload(db_session, created.source_id)
    assert (source.status, source.error_code) == (SourceStatus.FAILED, "internal_error")


async def test_unknown_job_type_fails_without_retry(
    db_session: AsyncSession, user_a: TestUser, deps: WorkerDeps
) -> None:
    job_id = await enqueue_job(
        db_session, type="bogus", user_id=user_a.id, payload={}, dedupe_key="bogus:1"
    )
    assert await drain(deps) == ["failed"]
    job = await db_session.get(Job, job_id, populate_existing=True)
    assert job is not None
    assert (job.status, job.last_error) == (JobStatus.FAILED, "unknown_job_type")


async def test_bad_payload_fails(
    db_session: AsyncSession, user_a: TestUser, deps: WorkerDeps
) -> None:
    await enqueue_job(
        db_session,
        type=INGEST_SOURCE,
        user_id=user_a.id,
        payload={"source_id": "not-a-uuid"},
        dedupe_key="ingest_source:x:v1",
    )
    assert await drain(deps) == ["failed"]
