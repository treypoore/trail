"""worker/local.py polling loop and the Postgres queue's DB operations."""

from __future__ import annotations

import asyncio
import datetime as dt
from typing import Any

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

import trail.worker.local as local
from trail.ai.providers.fake import FakeEmbeddingProvider
from trail.config import Settings
from trail.db.models import Job, JobStatus, Source, SourceKind, SourceStatus
from trail.db.repositories.jobs import ClaimedJob
from trail.db.session import SessionFactory
from trail.queue.base import enqueue_job
from trail.queue.postgres import claim_next_job, requeue_stale_jobs
from trail.worker.handlers import WorkerDeps

from .conftest import TestUser


@pytest.fixture
def deps(
    settings: Settings, session_factory: SessionFactory, fake_embedder: FakeEmbeddingProvider
) -> WorkerDeps:
    return WorkerDeps(settings=settings, session_factory=session_factory, embedder=fake_embedder)


async def _note(session: AsyncSession, user: TestUser) -> Source:
    source = Source(
        user_id=user.id,
        kind=SourceKind.TEXT_NOTE,
        raw_text="Retrieval practice strengthens memory. " * 20,
        status=SourceStatus.QUEUED,
    )
    session.add(source)
    await session.flush()
    return source


# ---------------------------------------------------------------------------- the loop
async def test_worker_exits_immediately_when_already_stopped(deps: WorkerDeps) -> None:
    stop = asyncio.Event()
    stop.set()
    assert await local.run(stop, deps) == 0


async def test_worker_processes_a_job_then_stops(
    db_session: AsyncSession, user_a: TestUser, deps: WorkerDeps, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = await _note(db_session, user_a)
    source_id = source.id
    await enqueue_job(
        db_session,
        type="ingest_source",
        user_id=user_a.id,
        payload={"source_id": str(source_id)},
        dedupe_key=f"ingest_source:{source_id}:v1",
    )
    stop = asyncio.Event()
    real_execute = local.execute_job
    outcomes: list[str] = []

    async def execute_then_stop(job: ClaimedJob, d: WorkerDeps) -> str:
        outcome = await real_execute(job, d)
        outcomes.append(outcome)
        stop.set()
        return outcome

    monkeypatch.setattr(local, "execute_job", execute_then_stop)
    assert await asyncio.wait_for(local.run(stop, deps, poll_seconds=0.01), timeout=10) == 1
    assert outcomes == ["succeeded"]
    status = await db_session.scalar(select(Source.status).where(Source.id == source_id))
    assert status == SourceStatus.READY


async def test_worker_survives_poll_errors(
    deps: WorkerDeps, monkeypatch: pytest.MonkeyPatch
) -> None:
    stop = asyncio.Event()
    calls = 0

    async def flaky_claim(_factory: Any) -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OSError("db down")
        stop.set()

    monkeypatch.setattr(local, "claim_next_job", flaky_claim)
    assert await asyncio.wait_for(local.run(stop, deps, poll_seconds=0.01), timeout=5) == 0
    assert calls == 2


async def test_worker_requeues_stale_jobs_on_start(
    deps: WorkerDeps, monkeypatch: pytest.MonkeyPatch
) -> None:
    swept: list[dt.timedelta] = []

    async def fake_requeue(_factory: Any, lease: dt.timedelta) -> int:
        swept.append(lease)
        return 0

    stop = asyncio.Event()

    async def claim_and_stop(_factory: Any) -> None:
        stop.set()

    monkeypatch.setattr(local, "requeue_stale_jobs", fake_requeue)
    monkeypatch.setattr(local, "claim_next_job", claim_and_stop)
    await local.run(stop, deps, poll_seconds=0.01)
    assert swept == [local.STALE_LEASE]


def test_build_deps_uses_worker_url_and_fake_ai(settings: Settings) -> None:
    deps, engine = local.build_deps(settings.model_copy(update={"ai_fake": True}))
    assert isinstance(deps.embedder, FakeEmbeddingProvider)
    assert engine.url.database == "trail_test"


# ------------------------------------------------------------------------- queue (DB)
async def test_enqueue_is_idempotent_on_dedupe_key(
    db_session: AsyncSession, user_a: TestUser
) -> None:
    kwargs: dict[str, Any] = {
        "type": "ingest_source",
        "user_id": user_a.id,
        "payload": {"source_id": "s"},
        "dedupe_key": "ingest_source:s:v1",
    }
    first = await enqueue_job(db_session, **kwargs)
    assert await enqueue_job(db_session, **kwargs) == first
    count = await db_session.scalar(
        select(func.count()).where(Job.dedupe_key == "ingest_source:s:v1")
    )
    assert count == 1


async def test_reset_requeues_the_same_row(db_session: AsyncSession, user_a: TestUser) -> None:
    key = "ingest_source:r:v1"
    job_id = await enqueue_job(
        db_session,
        type="ingest_source",
        user_id=user_a.id,
        payload={"source_id": "r"},
        dedupe_key=key,
    )
    await db_session.execute(
        update(Job)
        .where(Job.id == job_id)
        .values(
            status=JobStatus.DEAD,
            attempts=3,
            last_error="x",
            run_after=func.now() + dt.timedelta(hours=1),
        )
    )
    again = await enqueue_job(
        db_session,
        type="ingest_source",
        user_id=user_a.id,
        payload={"source_id": "r", "from_step": "extracting"},
        dedupe_key=key,
        reset=True,
    )
    assert again == job_id
    job = await db_session.get(Job, job_id, populate_existing=True)
    assert job is not None
    assert (job.status, job.attempts, job.last_error) == (JobStatus.QUEUED, 0, None)
    assert job.payload["from_step"] == "extracting"
    due = await db_session.scalar(select(Job.run_after <= func.now()).where(Job.id == job_id))
    assert due


async def test_reset_never_touches_another_users_job(
    db_session: AsyncSession, user_a: TestUser, user_b: TestUser
) -> None:
    key = "ingest_source:shared:v1"
    await enqueue_job(db_session, type="t", user_id=user_a.id, payload={}, dedupe_key=key)
    with pytest.raises(LookupError):
        await enqueue_job(
            db_session, type="t", user_id=user_b.id, payload={"evil": 1}, dedupe_key=key, reset=True
        )


async def test_claim_marks_running_and_skips_future_jobs(
    db_session: AsyncSession, user_a: TestUser, session_factory: SessionFactory
) -> None:
    later = await enqueue_job(
        db_session, type="t", user_id=user_a.id, payload={}, dedupe_key="later"
    )
    await db_session.execute(
        update(Job).where(Job.id == later).values(run_after=func.now() + dt.timedelta(minutes=5))
    )
    now_id = await enqueue_job(
        db_session, type="t", user_id=user_a.id, payload={}, dedupe_key="now"
    )
    claimed = await claim_next_job(session_factory)
    assert claimed is not None
    assert (claimed.id, claimed.attempts) == (now_id, 1)
    status = await db_session.scalar(select(Job.status).where(Job.id == now_id))
    assert status == JobStatus.RUNNING
    assert await claim_next_job(session_factory) is None


async def test_requeue_stale_only_touches_expired_running_jobs(
    db_session: AsyncSession, user_a: TestUser, session_factory: SessionFactory
) -> None:
    stale = await enqueue_job(db_session, type="t", user_id=user_a.id, payload={}, dedupe_key="a")
    fresh = await enqueue_job(db_session, type="t", user_id=user_a.id, payload={}, dedupe_key="b")
    await db_session.execute(
        update(Job).where(Job.id.in_([stale, fresh])).values(status=JobStatus.RUNNING, attempts=1)
    )
    await db_session.execute(
        update(Job).where(Job.id == stale).values(updated_at=func.now() - dt.timedelta(minutes=2))
    )
    assert await requeue_stale_jobs(session_factory) == 1
    rows = dict(
        (
            await db_session.execute(select(Job.id, Job.status).where(Job.id.in_([stale, fresh])))
        ).all()
    )
    assert rows == {stale: JobStatus.QUEUED, fresh: JobStatus.RUNNING}
    attempts = await db_session.scalar(select(Job.attempts).where(Job.id == stale))
    assert attempts == 1  # kept, so a job that keeps killing workers still ends up dead
