"""Job dispatch and job-row state transitions, shared by the local worker and (Phase 6) the
Lambda worker (D3).

:func:`execute_job` runs one claimed job and records the outcome on ``app.jobs``:
- success → ``succeeded``;
- :class:`PermanentJobError` (including an unknown job type) → ``failed``, no retry;
- any other exception → back to ``queued`` with ``run_after = now + 30 s · 2^attempts``, or,
  after :data:`MAX_ATTEMPTS`, ``dead`` plus the handler's ``on_dead`` hook (the source becomes
  ``failed(error_code)``).

``last_error`` holds only an error code and exception class name, never a message that could
carry source text or provider bodies.
"""

from __future__ import annotations

import contextlib
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from trail.ai.providers.base import EmbeddingProvider
from trail.config import Settings
from trail.db.repositories.jobs import ClaimedJob, JobRepository
from trail.db.session import SessionFactory
from trail.logging import get_logger
from trail.pipeline.run import Fetcher, PipelineContext, mark_source_failed, run_pipeline
from trail.queue.base import (
    INGEST_SOURCE,
    MAX_ATTEMPTS,
    PermanentJobError,
    backoff_delay,
)

log = get_logger("trail.worker.handlers")

INTERNAL_ERROR = "internal_error"


@dataclass
class WorkerDeps:
    settings: Settings
    session_factory: SessionFactory
    embedder: EmbeddingProvider
    llm: Any | None = None
    fetcher: Fetcher | None = None


class UnknownJobTypeError(PermanentJobError):
    def __init__(self, job_type: str) -> None:
        super().__init__("unknown_job_type", f"unknown job type {job_type!r}")


HandlerFn = Callable[[ClaimedJob, WorkerDeps], Awaitable[None]]
DeadHookFn = Callable[[ClaimedJob, WorkerDeps, str], Awaitable[None]]


@dataclass(frozen=True)
class Handler:
    run: HandlerFn
    on_dead: DeadHookFn | None = None


def _ingest_ids(job: ClaimedJob) -> tuple[uuid.UUID, uuid.UUID]:
    raw = job.payload.get("source_id")
    if job.user_id is None or not isinstance(raw, str):
        raise PermanentJobError("bad_payload", "ingest_source needs user_id and source_id")
    try:
        return job.user_id, uuid.UUID(raw)
    except ValueError as exc:
        raise PermanentJobError("bad_payload", "source_id is not a UUID") from exc


async def handle_ingest_source(job: ClaimedJob, deps: WorkerDeps) -> None:
    user_id, source_id = _ingest_ids(job)
    from_step = job.payload.get("from_step")
    ctx = PipelineContext(
        session_factory=deps.session_factory,
        settings=deps.settings,
        embedder=deps.embedder,
        user_id=user_id,
        source_id=source_id,
        job_id=job.id,
        llm=deps.llm,
        fetcher=deps.fetcher,
    )
    await run_pipeline(ctx, from_step=from_step if isinstance(from_step, str) else None)


async def ingest_dead(job: ClaimedJob, deps: WorkerDeps, error_code: str) -> None:
    user_id, source_id = _ingest_ids(job)
    await mark_source_failed(deps.session_factory, user_id, source_id, error_code)


HANDLERS: dict[str, Handler] = {
    INGEST_SOURCE: Handler(run=handle_ingest_source, on_dead=ingest_dead),
}


async def dispatch(job: ClaimedJob, deps: WorkerDeps) -> None:
    handler = HANDLERS.get(job.type)
    if handler is None:
        raise UnknownJobTypeError(job.type)
    await handler.run(job, deps)


async def execute_job(job: ClaimedJob, deps: WorkerDeps) -> str:
    """Run ``job`` and record the outcome. Returns succeeded | failed | retry | dead."""
    try:
        await dispatch(job, deps)
    except PermanentJobError as exc:
        failed_code = exc.error_code
        log.info("job_failed", job_id=str(job.id), type=job.type, code=failed_code)
        await _record(deps, lambda repo: repo.mark_failed(job.id, failed_code))
        return "failed"
    except Exception as exc:
        code = getattr(exc, "error_code", None) or INTERNAL_ERROR
        error = f"{code}: {type(exc).__name__}"
        if job.attempts >= MAX_ATTEMPTS:
            log.error("job_dead", job_id=str(job.id), type=job.type, error=error)
            await _record(deps, lambda repo: repo.mark_dead(job.id, error))
            handler = HANDLERS.get(job.type)
            if handler is not None and handler.on_dead is not None:
                with contextlib.suppress(PermanentJobError):
                    await handler.on_dead(job, deps, code)
            return "dead"
        delay = backoff_delay(job.attempts)
        log.warning(
            "job_retry",
            job_id=str(job.id),
            type=job.type,
            error=error,
            attempts=job.attempts,
            delay_s=delay.total_seconds(),
        )
        await _record(deps, lambda repo: repo.schedule_retry(job.id, error, delay))
        return "retry"
    await _record(deps, lambda repo: repo.mark_succeeded(job.id))
    return "succeeded"


async def _record(deps: WorkerDeps, change: Callable[[JobRepository], Awaitable[None]]) -> None:
    async with deps.session_factory() as session:
        await session.rollback()
        await change(JobRepository(session))
        await session.commit()
