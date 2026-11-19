"""Batch embedding for chunk texts (ARCHITECTURE §7 step 4).

Sends at most ``BATCH_SIZE`` (96) texts per provider call, preserves input order and sums
tokens and latency across batches. Retries on 429/5xx/timeouts live in the provider
(``OpenAIEmbeddingProvider``). The caller logs the ``app.llm_calls`` row from the returned
``EmbeddingResult`` (``trail.ai.call_log.log_llm_call``).
"""

from __future__ import annotations

from trail.ai.providers.base import EmbeddingProvider, EmbeddingProviderError, EmbeddingResult

BATCH_SIZE = 96


async def embed_texts(
    provider: EmbeddingProvider, texts: list[str], *, batch_size: int = BATCH_SIZE
) -> EmbeddingResult:
    if batch_size < 1:
        raise ValueError("batch_size must be >= 1")
    if any(not t.strip() for t in texts):
        # OpenAI rejects empty inputs; chunks are never empty, so this is a caller bug.
        raise ValueError("cannot embed empty or whitespace-only text")

    vectors: list[list[float]] = []
    tokens = 0
    latency = 0
    model = provider.model
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        res = await provider.embed(batch)
        if len(res.vectors) != len(batch):
            raise EmbeddingProviderError(
                "embed_bad_response", f"expected {len(batch)} vectors, got {len(res.vectors)}"
            )
        vectors.extend(res.vectors)
        tokens += res.input_tokens
        latency += res.latency_ms
        model = res.model
    return EmbeddingResult(vectors=vectors, model=model, input_tokens=tokens, latency_ms=latency)
