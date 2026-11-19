from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from trail.ai.providers.fake import FakeEmbeddingProvider
from trail.db import models as m
from trail.db.models import Chunk, Source, SourceKind, SourceStatus

SeedFn = Callable[..., Awaitable[tuple[Source, list[Chunk]]]]


@pytest.fixture
def embedder() -> FakeEmbeddingProvider:
    return FakeEmbeddingProvider(dimensions=m.EMBEDDING_DIM)


@pytest.fixture
def seed_source(db_session: AsyncSession, embedder: FakeEmbeddingProvider) -> SeedFn:
    async def _seed(
        user_id: uuid.UUID,
        title: str,
        texts: list[str],
        *,
        status: SourceStatus = SourceStatus.READY,
    ) -> tuple[Source, list[Chunk]]:
        source = Source(
            user_id=user_id,
            kind=SourceKind.TEXT_NOTE,
            title=title,
            raw_text="\n".join(texts),
            content_hash=f"h-{uuid.uuid4()}",
            char_count=sum(len(t) for t in texts),
            status=status,
        )
        db_session.add(source)
        await db_session.flush()
        chunks: list[Chunk] = []
        pos = 0
        for i, text in enumerate(texts):
            chunk = Chunk(
                user_id=user_id,
                source_id=source.id,
                ordinal=i,
                text=text,
                token_count=len(text) // 4,
                start_char=pos,
                end_char=pos + len(text),
                embedding=embedder.vector(text),
            )
            pos += len(text)
            chunks.append(chunk)
        db_session.add_all(chunks)
        await db_session.flush()
        return source, chunks

    return _seed
