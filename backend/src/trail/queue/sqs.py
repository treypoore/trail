"""SQS-backed queue (prod, D3). Skeleton for Phase 6: sends ``{"job_id": "<uuid>"}`` to a
standard queue (no ``MessageGroupId``). The Lambda worker loads the ``app.jobs`` row by id."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

from trail.config import Settings


class SqsJobQueue:
    def __init__(self, queue_url: str, client: Any) -> None:
        if not queue_url:
            raise ValueError("SQS_QUEUE_URL is required when QUEUE_BACKEND=sqs")
        self._queue_url = queue_url
        self._client = client

    @classmethod
    def from_settings(cls, settings: Settings) -> SqsJobQueue:
        import boto3

        return cls(settings.sqs_queue_url, boto3.client("sqs", region_name=settings.aws_region))

    async def dispatch(self, job_id: uuid.UUID) -> None:
        body = json.dumps({"job_id": str(job_id)})
        await asyncio.to_thread(
            self._client.send_message, QueueUrl=self._queue_url, MessageBody=body
        )
