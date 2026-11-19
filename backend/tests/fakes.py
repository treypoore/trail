"""Minimal AI provider stand-ins for tests.

Placeholders only: the real ``LLMProvider``/``EmbeddingProvider`` protocols and the shipped
``ai/providers/fake.py`` arrive in Phases 2-3; these stubs let fixtures be wired now.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from typing import Any


@dataclass
class FakeLLMProvider:
    """Returns queued JSON responses in order and records every call."""

    responses: list[str] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)

    def queue(self, *responses: str) -> None:
        self.responses.extend(responses)

    async def complete(self, **kwargs: Any) -> str:
        self.calls.append(kwargs)
        if not self.responses:
            raise AssertionError("FakeLLMProvider: no queued response")
        return self.responses.pop(0)


@dataclass
class FakeEmbeddingProvider:
    """Deterministic unit vectors derived from a hash of the text."""

    dim: int = 1536
    calls: list[list[str]] = field(default_factory=list)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [self._vector(t) for t in texts]

    def _vector(self, text: str) -> list[float]:
        seed = hashlib.sha256(text.encode()).digest()
        raw = [((seed[i % len(seed)] + i) % 251) / 251.0 - 0.5 for i in range(self.dim)]
        norm = math.sqrt(sum(x * x for x in raw)) or 1.0
        return [x / norm for x in raw]
