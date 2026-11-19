"""Deterministic fake providers for unit/API tests, E2E and key-less demos (AI_FAKE=true).

Never makes network calls.
"""

from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass, field
from typing import Any

from trail.ai.providers.base import EmbeddingResult

FAKE_EMBEDDING_MODEL = "fake-embedding"


class FakeEmbeddingProvider:
    """Hash-seeded, unit-norm vectors: the same text always maps to the same vector.

    ``dim`` is accepted as an alias of ``dimensions`` for the existing test fixture.
    ``calls`` records each batch passed to ``embed``.
    """

    def __init__(
        self,
        dimensions: int = 1536,
        *,
        dim: int | None = None,
        model: str = FAKE_EMBEDDING_MODEL,
    ) -> None:
        self.dimensions = dim if dim is not None else dimensions
        self.model = model
        self.calls: list[list[str]] = []

    @property
    def dim(self) -> int:
        return self.dimensions

    def vector(self, text: str) -> list[float]:
        seed = int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")
        rng = random.Random(seed)
        raw = [rng.gauss(0.0, 1.0) for _ in range(self.dimensions)]
        norm = math.sqrt(sum(x * x for x in raw)) or 1.0
        return [x / norm for x in raw]

    @staticmethod
    def token_estimate(text: str) -> int:
        return max(1, len(text) // 4)

    async def embed(self, texts: list[str]) -> EmbeddingResult:
        self.calls.append(list(texts))
        return EmbeddingResult(
            vectors=[self.vector(t) for t in texts],
            model=self.model,
            input_tokens=sum(self.token_estimate(t) for t in texts),
            latency_ms=0,
        )


@dataclass
class FakeLLMProvider:
    """Placeholder until Phase 3: returns queued responses in order and records every call."""

    responses: list[str] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)

    def queue(self, *responses: str) -> None:
        self.responses.extend(responses)

    async def complete(self, **kwargs: Any) -> str:
        self.calls.append(kwargs)
        if not self.responses:
            raise AssertionError("FakeLLMProvider: no queued response")
        return self.responses.pop(0)
