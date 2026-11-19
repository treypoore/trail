"""``pipeline.embed.embed_texts``: batching, order, aggregation. Pure: no DB, no network."""

from __future__ import annotations

import pytest

from trail.ai.providers.base import EmbeddingProviderError, EmbeddingResult
from trail.ai.providers.fake import FakeEmbeddingProvider
from trail.pipeline.embed import BATCH_SIZE, embed_texts


class LatencyFake(FakeEmbeddingProvider):
    async def embed(self, texts: list[str]) -> EmbeddingResult:
        r = await super().embed(texts)
        r.latency_ms = 10
        return r


async def test_batches_of_96_preserve_order_and_sum_usage() -> None:
    p = LatencyFake(dimensions=8)
    texts = [f"chunk {i}" for i in range(250)]
    r = await embed_texts(p, texts)
    assert BATCH_SIZE == 96
    assert [len(c) for c in p.calls] == [96, 96, 58]
    assert [t for call in p.calls for t in call] == texts
    assert r.vectors == [p.vector(t) for t in texts]
    assert r.input_tokens == sum(p.token_estimate(t) for t in texts)
    assert r.latency_ms == 30
    assert r.model == p.model


async def test_exact_multiple_of_batch_size() -> None:
    p = FakeEmbeddingProvider(dimensions=4)
    await embed_texts(p, [f"t{i}" for i in range(192)])
    assert [len(c) for c in p.calls] == [96, 96]


async def test_empty_input_makes_no_call() -> None:
    p = FakeEmbeddingProvider(dimensions=4)
    r = await embed_texts(p, [])
    assert r.vectors == []
    assert r.input_tokens == 0
    assert p.calls == []


async def test_rejects_empty_text() -> None:
    with pytest.raises(ValueError, match="empty"):
        await embed_texts(FakeEmbeddingProvider(dimensions=4), ["ok", "  "])


async def test_count_mismatch_raises() -> None:
    class Short(FakeEmbeddingProvider):
        async def embed(self, texts: list[str]) -> EmbeddingResult:
            r = await super().embed(texts)
            r.vectors = r.vectors[:-1]
            return r

    with pytest.raises(EmbeddingProviderError) as exc_info:
        await embed_texts(Short(dimensions=4), ["a", "b"])
    assert exc_info.value.code == "embed_bad_response"


async def test_provider_error_propagates() -> None:
    class Failing(FakeEmbeddingProvider):
        async def embed(self, texts: list[str]) -> EmbeddingResult:
            raise EmbeddingProviderError("embed_unavailable", "down", retryable=True)

    with pytest.raises(EmbeddingProviderError):
        await embed_texts(Failing(dimensions=4), ["a"])
