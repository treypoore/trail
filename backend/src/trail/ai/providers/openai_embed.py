"""OpenAI embeddings provider (AI_SPEC §1; model and dimensions from settings).

API reference: https://platform.openai.com/docs/api-reference/embeddings/create
- ``client.embeddings.create(model=..., input=[...], dimensions=...)``; ``data[i].index`` maps each
  vector back to its input, ``usage.prompt_tokens`` is the billed input.
- Limits: at most 2048 inputs per request, 8192 tokens per input, empty strings rejected.
  ``pipeline/embed.py`` sends at most 96 inputs per call; chunks are at most 600 tokens.
- ``dimensions`` is only supported by ``text-embedding-3*`` models.

Retries: the SDK's own retries are disabled (``max_retries=0``) so this class owns the policy:
up to 3 attempts on 429, 5xx, timeouts and connection errors, with jittered exponential backoff.
Never logs the API key or the input text.
"""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from typing import Any

import openai
import structlog
from openai import AsyncOpenAI

from trail.ai.providers.base import AIConfigurationError, EmbeddingProviderError, EmbeddingResult

log = structlog.stdlib.get_logger("trail.ai.openai_embed")

DEFAULT_TIMEOUT_S = 20.0
DEFAULT_MAX_ATTEMPTS = 3
BACKOFF_BASE_S = 0.5
BACKOFF_CAP_S = 8.0


def _classify(exc: Exception) -> tuple[str, bool, int | None]:
    """Map an SDK exception to (error_code, retryable, http_status)."""
    if isinstance(exc, openai.APITimeoutError):
        return "embed_timeout", True, None
    if isinstance(exc, openai.APIConnectionError):
        return "embed_connection", True, None
    if isinstance(exc, openai.RateLimitError):
        return "embed_rate_limited", True, 429
    if isinstance(exc, openai.APIStatusError):
        status = exc.status_code
        if status >= 500:
            return "embed_unavailable", True, status
        if status in (401, 403):
            return "embed_auth", False, status
        return "embed_bad_request", False, status
    return "embed_error", False, None


class OpenAIEmbeddingProvider:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        dimensions: int,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        client: Any | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if client is None and not api_key:
            raise AIConfigurationError(
                "OPENAI_API_KEY is not set; set it, or set AI_FAKE=true for the fake provider"
            )
        self.model = model
        self.dimensions = dimensions
        self._max_attempts = max(1, max_attempts)
        self._sleep = sleep
        self._client = client or AsyncOpenAI(api_key=api_key, timeout=timeout_s, max_retries=0)

    def __repr__(self) -> str:  # never include the key
        return f"OpenAIEmbeddingProvider(model={self.model!r}, dimensions={self.dimensions})"

    def _backoff(self, attempt: int) -> float:
        # Full jitter: uniform(0, min(cap, base * 2^attempt)).
        return random.uniform(0, min(BACKOFF_CAP_S, BACKOFF_BASE_S * (2**attempt)))

    async def embed(self, texts: list[str]) -> EmbeddingResult:
        if not texts:
            return EmbeddingResult(vectors=[], model=self.model, input_tokens=0, latency_ms=0)
        kwargs: dict[str, Any] = {"model": self.model, "input": list(texts)}
        if self.model.startswith("text-embedding-3"):
            kwargs["dimensions"] = self.dimensions

        started = time.monotonic()
        for attempt in range(self._max_attempts):
            try:
                resp = await self._client.embeddings.create(**kwargs)
            except Exception as exc:
                code, retryable, status = _classify(exc)
                last_attempt = attempt + 1 >= self._max_attempts
                log.warning(
                    "embedding_call_failed",
                    model=self.model,
                    batch_size=len(texts),
                    attempt=attempt + 1,
                    error_code=code,
                    http_status=status,
                    will_retry=retryable and not last_attempt,
                )
                if not retryable or last_attempt:
                    raise EmbeddingProviderError(
                        code, f"embedding request failed ({code})", retryable=retryable
                    ) from exc
                await self._sleep(self._backoff(attempt))
                continue

            data = sorted(resp.data, key=lambda d: d.index)
            vectors = [list(d.embedding) for d in data]
            if len(vectors) != len(texts):
                raise EmbeddingProviderError(
                    "embed_bad_response", f"expected {len(texts)} vectors, got {len(vectors)}"
                )
            if any(len(v) != self.dimensions for v in vectors):
                raise EmbeddingProviderError(
                    "embed_bad_response", f"expected {self.dimensions}-d vectors"
                )
            usage = getattr(resp, "usage", None)
            return EmbeddingResult(
                vectors=vectors,
                model=getattr(resp, "model", None) or self.model,
                input_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
                latency_ms=int((time.monotonic() - started) * 1000),
            )
        raise AssertionError("unreachable")  # pragma: no cover
