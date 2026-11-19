"""AI provider adapters and factories (AI_SPEC §1)."""

from __future__ import annotations

from trail.ai.providers.base import (
    AIConfigurationError,
    EmbeddingProvider,
    EmbeddingProviderError,
    EmbeddingResult,
)
from trail.config import Settings

__all__ = [
    "AIConfigurationError",
    "EmbeddingProvider",
    "EmbeddingProviderError",
    "EmbeddingResult",
    "get_embedding_provider",
    "uses_fake_ai",
]


def uses_fake_ai(settings: Settings) -> bool:
    """Fake providers when AI_FAKE=true or ENV=test: tests never make billable calls."""
    return settings.ai_fake or settings.env == "test"


def get_embedding_provider(settings: Settings) -> EmbeddingProvider:
    if uses_fake_ai(settings):
        from trail.ai.providers.fake import FakeEmbeddingProvider

        return FakeEmbeddingProvider(dimensions=settings.embedding_dim)

    from trail.ai.providers.openai_embed import OpenAIEmbeddingProvider

    # Raises AIConfigurationError when OPENAI_API_KEY is empty.
    return OpenAIEmbeddingProvider(
        api_key=settings.openai_api_key.get_secret_value(),
        model=settings.embedding_model,
        dimensions=settings.embedding_dim,
    )
