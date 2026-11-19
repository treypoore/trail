"""SQS-triggered worker Lambda: ``trail.worker.lambda_handler.handler`` (D3, DEPLOY §5).

Message contract on ``trail-jobs``: ``{"job_id": "<uuid>"}`` from the API (the ``app.jobs`` row is
the source of truth; the message only names it) or ``{"scheduled": "keepalive" | "weekly_fanout"}``
from EventBridge.

Partial-batch semantics (``reportBatchItemFailures``). A record is reported as a batch item
failure ONLY for an unexpected infrastructure error (DB unreachable, SQS send failed, ...), so SQS
redelivers just that record. Everything ``execute_job`` already handled and persisted returns
SUCCESS for its record, so SQS never double-retries it:

- ``succeeded`` / ``failed`` (permanent) / ``dead``: final, recorded on the row;
- ``retry``: the row is back to ``queued`` with ``run_after``; this handler re-sends
  ``{"job_id"}`` with ``DelaySeconds = backoff`` (the SQS visibility timeout of 1800 s is far too
  long for a 30/60 s backoff). The retry is owned by the job row, not by SQS redelivery, so
  SQS's ``maxReceiveCount`` only ever counts infrastructure failures;
- a missing, finished, or already-running (fresh heartbeat) job is a duplicate delivery: dropped.

One event loop lives for the whole container (not ``asyncio.run`` per invocation): the LLM and
embedding clients keep httpx pools that are bound to the loop they first ran on, and a fresh loop
per invocation would break them on warm starts. Dependencies are built once per cold start.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from trail.config import Settings, get_settings
from trail.db.models import JobStatus
from trail.db.repositories.jobs import JobRepository
from trail.logging import configure_logging, get_logger
from trail.queue.base import JobQueue, backoff_delay, build_job_queue
from trail.worker.handlers import WorkerDeps, execute_job
from trail.worker.local import build_deps

log = get_logger("trail.worker.lambda")

# A ``running`` job whose heartbeat is older than this lost its Lambda (timeout 300 s).
LAMBDA_STALE_LEASE = dt.timedelta(seconds=330)
KEEPALIVE = "keepalive"
WEEKLY_FANOUT = "weekly_fanout"


@dataclass
class Runtime:
    deps: WorkerDeps
    engine: AsyncEngine
    queue: JobQueue
    loop: asyncio.AbstractEventLoop


_runtime: Runtime | None = None


def build_runtime(settings: Settings | None = None) -> Runtime:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    deps, engine = build_deps(settings)
    return Runtime(
        deps=deps, engine=engine, queue=build_job_queue(settings), loop=asyncio.new_event_loop()
    )


def get_runtime() -> Runtime:
    global _runtime
    if _runtime is None:
        _runtime = build_runtime()
    return _runtime


async def _keepalive(deps: WorkerDeps) -> None:
    async with deps.session_factory() as session:
        await session.execute(text("SELECT 1"))


async def _process_job(job_id: uuid.UUID, rt: Runtime) -> None:
    async with rt.deps.session_factory() as session:
        claimed, current = await JobRepository(session).claim_by_id(job_id, LAMBDA_STALE_LEASE)
        await session.commit()
    if claimed is None:
        if current is None:
            log.warning("job_not_found", job_id=str(job_id))
        elif current.status == JobStatus.QUEUED:
            # Delivered before run_after (clock/delay skew): send it again for when it is due.
            wait = max(1, int((current.run_after - dt.datetime.now(dt.UTC)).total_seconds()) + 1)
            await rt.queue.dispatch(job_id, delay_seconds=wait)
            log.info("job_not_due_redelivered", job_id=str(job_id), delay_s=wait)
        else:
            log.info("job_duplicate_delivery", job_id=str(job_id), status=current.status.value)
        return
    outcome = await execute_job(claimed, rt.deps)
    log.info("lambda_job_done", job_id=str(job_id), type=claimed.type, outcome=outcome)
    if outcome == "retry":
        delay = int(backoff_delay(claimed.attempts).total_seconds())
        await rt.queue.dispatch(job_id, delay_seconds=delay)


def _parse_body(body: Any) -> dict[str, Any] | None:
    try:
        parsed = json.loads(body)
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


async def _process_record(record: dict[str, Any], rt: Runtime) -> None:
    message = _parse_body(record.get("body"))
    if message is None:
        log.error("sqs_bad_message", reason="not a JSON object")
        return
    raw_job_id = message.get("job_id")
    scheduled = message.get("scheduled")
    if isinstance(raw_job_id, str):
        try:
            job_id = uuid.UUID(raw_job_id)
        except ValueError:
            log.error("sqs_bad_message", reason="job_id is not a UUID")
            return
        await _process_job(job_id, rt)
    elif scheduled == KEEPALIVE:
        await _keepalive(rt.deps)
        log.info("keepalive_ok")
    elif scheduled == WEEKLY_FANOUT:
        # Weekly reports are deferred (Phase 8): the schedule is disabled by default; if it fires
        # anyway it must be a harmless no-op.
        log.info("weekly_fanout_ignored", enabled=rt.deps.settings.weekly_reports_enabled)
    else:
        log.error("sqs_unknown_message", keys=sorted(message)[:5])


async def process_batch(event: dict[str, Any], rt: Runtime) -> dict[str, Any]:
    failures: list[dict[str, str]] = []
    for record in event.get("Records", []):
        message_id = str(record.get("messageId", ""))
        try:
            await _process_record(record, rt)
        except Exception as exc:  # infrastructure failure: let SQS redeliver this record only
            log.error("sqs_record_failed", message_id=message_id, error=type(exc).__name__)
            failures.append({"itemIdentifier": message_id})
    return {"batchItemFailures": failures}


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    rt = get_runtime()
    return rt.loop.run_until_complete(process_batch(event, rt))
