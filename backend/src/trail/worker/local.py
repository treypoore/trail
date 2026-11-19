"""Local worker entrypoint: ``python -m trail.worker.local``.

Polls the Postgres queue (``app.jobs``) on ``worker_database_url``: claim one due job
(``FOR UPDATE SKIP LOCKED``, short transaction), run it through ``worker.handlers``, repeat.
On start, and every :data:`SWEEP_SECONDS`, ``running`` jobs with a stale heartbeat are put back
to ``queued`` (a worker killed mid-job, AC2.5). SIGINT/SIGTERM stop it after the current job.
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import signal
import time

from sqlalchemy.ext.asyncio import AsyncEngine

from trail.ai.providers import build_llm, get_embedding_provider
from trail.ai.providers.base import AIConfigurationError
from trail.config import Settings, get_settings
from trail.db.session import create_engine, create_session_factory
from trail.logging import configure_logging, get_logger
from trail.queue.postgres import STALE_LEASE, claim_next_job, requeue_stale_jobs
from trail.worker.handlers import WorkerDeps, execute_job

POLL_SECONDS = 1.0
SWEEP_SECONDS = 30.0

log = get_logger("trail.worker.local")


async def _wait(stop: asyncio.Event, seconds: float) -> None:
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(stop.wait(), timeout=seconds)


async def run(
    stop: asyncio.Event,
    deps: WorkerDeps,
    *,
    poll_seconds: float = POLL_SECONDS,
    sweep_seconds: float = SWEEP_SECONDS,
    lease: dt.timedelta = STALE_LEASE,
) -> int:
    """Process jobs until ``stop`` is set. Returns the number of jobs executed."""
    processed = 0
    log.info("worker_started", poll_seconds=poll_seconds)
    last_sweep = float("-inf")
    while not stop.is_set():
        try:
            if time.monotonic() - last_sweep >= sweep_seconds:
                requeued = await requeue_stale_jobs(deps.session_factory, lease)
                if requeued:
                    log.warning("worker_requeued_stale_jobs", count=requeued)
                last_sweep = time.monotonic()
            job = await claim_next_job(deps.session_factory)
        except Exception as exc:  # DB hiccup: keep the loop alive
            log.error("worker_poll_error", error=type(exc).__name__)
            await _wait(stop, poll_seconds)
            continue
        if job is None:
            await _wait(stop, poll_seconds)
            continue
        outcome = await execute_job(job, deps)
        processed += 1
        log.info("worker_job_done", job_id=str(job.id), type=job.type, outcome=outcome)
    log.info("worker_stopped", processed=processed)
    return processed


def build_deps(settings: Settings) -> tuple[WorkerDeps, AsyncEngine]:
    engine = create_engine(settings, settings.worker_database_url)
    try:
        llm = build_llm(settings)
    except AIConfigurationError:
        llm = None  # sources needing AI fail with ai_unavailable; the worker still runs
        log.warning("llm_not_configured")
    deps = WorkerDeps(
        settings=settings,
        session_factory=create_session_factory(engine),
        embedder=get_embedding_provider(settings),
        llm=llm,
    )
    return deps, engine


async def _main() -> None:
    settings = get_settings()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    deps, engine = build_deps(settings)
    try:
        await run(stop, deps)
    finally:
        await engine.dispose()


def main() -> None:
    configure_logging(get_settings().log_level)
    asyncio.run(_main())


if __name__ == "__main__":
    main()
