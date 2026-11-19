"""SQS worker Lambda: batch semantics against local Docker Postgres."""

from __future__ import annotations

import asyncio
import datetime as dt
import uuid
from typing import Any

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

import trail.worker.lambda_handler as lh
from trail.ai.providers.fake import FakeEmbeddingProvider
from trail.config import Settings
from trail.db.models import Job, JobStatus, Source, SourceKind, SourceStatus
from trail.db.session import SessionFactory
from trail.queue.base import enqueue_job
from trail.worker.handlers import WorkerDeps

from .conftest import TestUser
from .lambda_events import sqs_event


class _RecordingQueue:
    def __init__(self) -> None:
        self.sent: list[tuple[uuid.UUID, int]] = []

    async def dispatch(self, job_id: uuid.UUID, *, delay_seconds: int = 0) -> None:
        self.sent.append((job_id, delay_seconds))


@pytest.fixture
def queue() -> _RecordingQueue:
    return _RecordingQueue()


@pytest.fixture
def rt(
    settings: Settings,
    session_factory: SessionFactory,
    fake_embedder: FakeEmbeddingProvider,
    queue: _RecordingQueue,
) -> lh.Runtime:
    deps = WorkerDeps(settings=settings, session_factory=session_factory, embedder=fake_embedder)
    return lh.Runtime(
        deps=deps,
        engine=None,  # type: ignore[arg-type]
        queue=queue,
        loop=asyncio.new_event_loop(),
    )


async def _queued_note_job(session: AsyncSession, user: TestUser) -> uuid.UUID:
    source = Source(
        user_id=user.id,
        kind=SourceKind.TEXT_NOTE,
        raw_text="Retrieval practice strengthens memory. " * 20,
        status=SourceStatus.QUEUED,
    )
    session.add(source)
    await session.flush()
    return await enqueue_job(
        session,
        type="ingest_source",
        user_id=user.id,
        payload={"source_id": str(source.id)},
        dedupe_key=f"ingest_source:{source.id}:v1",
    )


async def _job(session: AsyncSession, job_id: uuid.UUID) -> Job:
    row = (
        await session.execute(
            select(Job).where(Job.id == job_id).execution_options(populate_existing=True)
        )
    ).scalar_one()
    return row


async def test_job_message_runs_the_job_and_succeeds(
    db_session: AsyncSession, user_a: TestUser, rt: lh.Runtime
) -> None:
    job_id = await _queued_note_job(db_session, user_a)
    result = await lh.process_batch(sqs_event({"job_id": str(job_id)}), rt)
    assert result == {"batchItemFailures": []}
    job = await _job(db_session, job_id)
    assert job.status == JobStatus.SUCCEEDED
    assert job.attempts == 1


async def test_duplicate_delivery_of_a_finished_job_is_dropped(
    db_session: AsyncSession, user_a: TestUser, rt: lh.Runtime
) -> None:
    job_id = await _queued_note_job(db_session, user_a)
    event = sqs_event({"job_id": str(job_id)})
    await lh.process_batch(event, rt)
    assert await lh.process_batch(event, rt) == {"batchItemFailures": []}
    assert (await _job(db_session, job_id)).attempts == 1  # not run twice


async def test_failing_record_gives_exactly_one_batch_item_failure(
    db_session: AsyncSession,
    user_a: TestUser,
    rt: lh.Runtime,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    good = await _queued_note_job(db_session, user_a)
    bad = await _queued_note_job(db_session, user_a)
    real = lh.execute_job

    async def flaky(job: Any, deps: WorkerDeps) -> str:
        if job.id == bad:
            raise ConnectionError("database unreachable")  # infrastructure, not a job error
        return await real(job, deps)

    monkeypatch.setattr(lh, "execute_job", flaky)
    event = sqs_event({"job_id": str(good)}, {"job_id": str(bad)}, {"scheduled": "keepalive"})
    result = await lh.process_batch(event, rt)
    assert result == {"batchItemFailures": [{"itemIdentifier": "msg-1"}]}
    assert (await _job(db_session, good)).status == JobStatus.SUCCEEDED


async def test_handled_permanent_failure_is_success_for_sqs(
    db_session: AsyncSession, user_a: TestUser, rt: lh.Runtime
) -> None:
    job_id = await _queued_note_job(db_session, user_a)
    await db_session.execute(update(Job).where(Job.id == job_id).values(type="no_such_type"))
    result = await lh.process_batch(sqs_event({"job_id": str(job_id)}), rt)
    assert result == {"batchItemFailures": []}
    job = await _job(db_session, job_id)
    assert job.status == JobStatus.FAILED
    assert job.last_error == "unknown_job_type"


async def test_retry_is_resent_with_backoff_delay_and_is_success_for_sqs(
    db_session: AsyncSession,
    user_a: TestUser,
    rt: lh.Runtime,
    queue: _RecordingQueue,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = await _queued_note_job(db_session, user_a)

    async def boom(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("transient")

    monkeypatch.setattr("trail.worker.handlers.run_pipeline", boom)
    result = await lh.process_batch(sqs_event({"job_id": str(job_id)}), rt)
    assert result == {"batchItemFailures": []}
    job = await _job(db_session, job_id)
    assert job.status == JobStatus.QUEUED  # back on the table with run_after set
    assert job.run_after > dt.datetime.now(dt.UTC)
    assert queue.sent == [(job_id, 60)]  # 30 s * 2**attempts(1)


async def test_message_delivered_before_run_after_is_resent_not_run(
    db_session: AsyncSession, user_a: TestUser, rt: lh.Runtime, queue: _RecordingQueue
) -> None:
    job_id = await _queued_note_job(db_session, user_a)
    await db_session.execute(
        update(Job).where(Job.id == job_id).values(run_after=func.now() + dt.timedelta(seconds=90))
    )
    result = await lh.process_batch(sqs_event({"job_id": str(job_id)}), rt)
    assert result == {"batchItemFailures": []}
    assert (await _job(db_session, job_id)).attempts == 0
    assert len(queue.sent) == 1
    assert queue.sent[0][0] == job_id
    assert 85 <= queue.sent[0][1] <= 95


async def test_stale_running_job_is_reclaimed(
    db_session: AsyncSession, user_a: TestUser, rt: lh.Runtime
) -> None:
    job_id = await _queued_note_job(db_session, user_a)
    await db_session.execute(
        update(Job)
        .where(Job.id == job_id)
        .values(status=JobStatus.RUNNING, attempts=1, updated_at=func.now() - dt.timedelta(hours=1))
    )
    assert await lh.process_batch(sqs_event({"job_id": str(job_id)}), rt) == {
        "batchItemFailures": []
    }
    job = await _job(db_session, job_id)
    assert job.status == JobStatus.SUCCEEDED
    assert job.attempts == 2


async def test_fresh_running_job_is_left_alone(
    db_session: AsyncSession, user_a: TestUser, rt: lh.Runtime
) -> None:
    job_id = await _queued_note_job(db_session, user_a)
    await db_session.execute(
        update(Job).where(Job.id == job_id).values(status=JobStatus.RUNNING, attempts=1)
    )
    await lh.process_batch(sqs_event({"job_id": str(job_id)}), rt)
    job = await _job(db_session, job_id)
    assert job.status == JobStatus.RUNNING
    assert job.attempts == 1


async def test_unknown_job_id_is_dropped(rt: lh.Runtime) -> None:
    result = await lh.process_batch(sqs_event({"job_id": str(uuid.uuid4())}), rt)
    assert result == {"batchItemFailures": []}


async def test_keepalive_runs_select_1(rt: lh.Runtime, monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[bool] = []
    real = lh._keepalive

    async def spy(deps: WorkerDeps) -> None:
        await real(deps)
        ran.append(True)

    monkeypatch.setattr(lh, "_keepalive", spy)
    result = await lh.process_batch(sqs_event({"scheduled": "keepalive"}), rt)
    assert result == {"batchItemFailures": []}
    assert ran == [True]


async def test_keepalive_db_failure_is_a_batch_failure(
    rt: lh.Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def down(_deps: WorkerDeps) -> None:
        raise ConnectionError("db down")

    monkeypatch.setattr(lh, "_keepalive", down)
    result = await lh.process_batch(sqs_event({"scheduled": "keepalive"}), rt)
    assert result == {"batchItemFailures": [{"itemIdentifier": "msg-0"}]}


async def test_weekly_fanout_is_a_noop(rt: lh.Runtime, db_session: AsyncSession) -> None:
    before = await db_session.scalar(select(func.count()).select_from(Job))
    result = await lh.process_batch(sqs_event({"scheduled": "weekly_fanout"}), rt)
    assert result == {"batchItemFailures": []}
    assert await db_session.scalar(select(func.count()).select_from(Job)) == before


@pytest.mark.parametrize(
    "body",
    ["not json", "[1,2]", '"str"', {"hello": "world"}, {"scheduled": "other"}, {"job_id": "nope"}],
)
async def test_unknown_shapes_are_rejected_without_failing_the_batch(
    rt: lh.Runtime, body: Any
) -> None:
    result = await lh.process_batch(sqs_event(body, {"scheduled": "keepalive"}), rt)
    assert result == {"batchItemFailures": []}


def test_handler_uses_one_loop_and_reports_failures(
    rt: lh.Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lh, "_runtime", rt)
    event = sqs_event({"hello": "world"})
    assert lh.handler(event, None) == {"batchItemFailures": []}
    assert lh.handler(event, None) == {"batchItemFailures": []}  # second warm invocation
