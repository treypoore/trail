"""SQS-backed queue (prod, D3): sends ``{"job_id": "<uuid>"}`` to a standard queue (no
``MessageGroupId``). The ``app.jobs`` row stays the source of truth; the Lambda worker loads and
claims it by id. A retry with backoff is re-sent with ``DelaySeconds`` (SQS maximum 900)."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

from trail.config import Settings

SQS_MAX_DELAY_SECONDS = 900


class SqsJobQueue:
    def __init__(self, queue_url: str, client: Any) -> None:
        if not queue_url:
            raise ValueError("SQS_QUEUE_URL is required when QUEUE_BACKEND=sqs")
        self._queue_url = queue_url
        self._client = client

    @classmethod
    def from_settings(cls, settings: Settings) -> SqsJobQueue:
        import boto3
        from botocore.config import Config

        client = boto3.client(
            "sqs",
            region_name=settings.aws_region,
            config=Config(connect_timeout=3, read_timeout=5, retries={"max_attempts": 3}),
        )
        return cls(settings.sqs_queue_url, client)

    async def dispatch(self, job_id: uuid.UUID, *, delay_seconds: int = 0) -> None:
        kwargs: dict[str, Any] = {
            "QueueUrl": self._queue_url,
            "MessageBody": json.dumps({"job_id": str(job_id)}),
        }
        delay = max(0, min(int(delay_seconds), SQS_MAX_DELAY_SECONDS))
        if delay:
            kwargs["DelaySeconds"] = delay
        await asyncio.to_thread(self._client.send_message, **kwargs)
