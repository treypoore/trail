"""queue/base.py helpers and the SQS skeleton (boto3 stubbed)."""

from __future__ import annotations

import datetime as dt
import json
import uuid
from typing import Any

import pytest

from trail.config import Settings
from trail.queue.base import backoff_delay, build_job_queue, ingest_dedupe_key
from trail.queue.postgres import PostgresJobQueue
from trail.queue.sqs import SqsJobQueue


def test_backoff_is_30s_times_two_to_the_attempts() -> None:
    assert backoff_delay(0) == dt.timedelta(seconds=30)
    assert backoff_delay(1) == dt.timedelta(seconds=60)
    assert backoff_delay(2) == dt.timedelta(seconds=120)


def test_ingest_dedupe_key() -> None:
    sid = uuid.UUID("00000000-0000-4000-8000-000000000001")
    assert ingest_dedupe_key(sid, 1) == f"ingest_source:{sid}:v1"


def test_build_job_queue_defaults_to_postgres() -> None:
    assert isinstance(build_job_queue(Settings(_env_file=None, env="test")), PostgresJobQueue)


class _StubSqs:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def send_message(self, **kwargs: Any) -> dict[str, str]:
        self.sent.append(kwargs)
        return {"MessageId": "m-1"}


async def test_sqs_dispatch_sends_job_id_body() -> None:
    stub = _StubSqs()
    queue = SqsJobQueue("https://sqs.us-east-2.amazonaws.com/1/trail-jobs", stub)
    job_id = uuid.uuid4()
    await queue.dispatch(job_id)
    assert len(stub.sent) == 1
    msg = stub.sent[0]
    assert msg["QueueUrl"].endswith("/trail-jobs")
    assert json.loads(msg["MessageBody"]) == {"job_id": str(job_id)}
    assert "MessageGroupId" not in msg  # standard queue


def test_sqs_requires_queue_url() -> None:
    with pytest.raises(ValueError, match="SQS_QUEUE_URL"):
        SqsJobQueue("", _StubSqs())
