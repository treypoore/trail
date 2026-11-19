"""AI provider fakes for tests.

The implementations live in ``trail.ai.providers.fake`` (shipped, so AI_FAKE=true demos and E2E
use the same code); this module re-exports them under the names the fixtures already import.
"""

from __future__ import annotations

from trail.ai.providers.fake import FakeEmbeddingProvider, FakeLLMProvider

__all__ = ["FakeEmbeddingProvider", "FakeLLMProvider"]
