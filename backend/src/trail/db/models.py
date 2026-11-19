"""SQLAlchemy models for every table in docs/ARCHITECTURE.md §4 (schema ``app``).

Notes:
- Enum types are created by the migration, so every ``ENUM`` uses ``create_type=False``.
- ``Vector(1536)`` is deliberately unqualified: Docker has the ``vector`` type in ``public`` and
  Supabase in ``extensions``; both resolve through the search_path.
- Every user-owned table has ``user_id`` and an index that leads with it. ``app.llm_calls``
  deliberately has no foreign key to users (ARCHITECTURE §4), so account deletion removes those
  rows explicitly.
- Keep this file in lockstep with ``alembic/versions``; ``tests/db/test_migrations.py`` fails if
  autogenerate would emit any operation.
"""

from __future__ import annotations

import datetime as dt
import enum
import uuid
from decimal import Decimal
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    REAL,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    Double,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    PrimaryKeyConstraint,
    SmallInteger,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ENUM, JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from trail.db.base import APP_SCHEMA, Base

EMBEDDING_DIM = 1536

__all__ = [
    "EMBEDDING_DIM",
    "Card",
    "CardStatus",
    "CardType",
    "Chunk",
    "Concept",
    "ConceptEdge",
    "ConceptMention",
    "ConceptStatus",
    "Correction",
    "DeletedUser",
    "EdgeOrigin",
    "Goal",
    "Job",
    "JobStatus",
    "LlmCall",
    "RelationType",
    "Review",
    "Source",
    "SourceKind",
    "SourceStatus",
    "TutorMessage",
    "TutorThread",
    "UsageDaily",
    "User",
    "WeeklyReport",
]


# --------------------------------------------------------------------------------------- enums
class SourceKind(enum.StrEnum):
    ARTICLE_URL = "article_url"
    YOUTUBE_URL = "youtube_url"
    TEXT_NOTE = "text_note"
    TRANSCRIPT = "transcript"


class SourceStatus(enum.StrEnum):
    QUEUED = "queued"
    FETCHING = "fetching"
    EXTRACTING = "extracting"
    CHUNKING = "chunking"
    EMBEDDING = "embedding"
    MAPPING = "mapping"
    GENERATING_CARDS = "generating_cards"
    READY = "ready"
    NEEDS_INPUT = "needs_input"
    FAILED = "failed"


class ConceptStatus(enum.StrEnum):
    ACTIVE = "active"
    MERGED = "merged"
    DELETED = "deleted"


class RelationType(enum.StrEnum):
    PREREQUISITE_OF = "prerequisite_of"
    PART_OF = "part_of"
    EXAMPLE_OF = "example_of"
    CONTRASTS_WITH = "contrasts_with"
    CAUSES = "causes"
    RELATED_TO = "related_to"


class EdgeOrigin(enum.StrEnum):
    LLM = "llm"
    CO_OCCURRENCE = "co_occurrence"
    USER = "user"


class CardType(enum.StrEnum):
    RECALL = "recall"
    MCQ = "mcq"


class CardStatus(enum.StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    DELETED = "deleted"


class JobStatus(enum.StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    DEAD = "dead"


def _pg_enum(py_enum: type[enum.StrEnum], name: str) -> ENUM:
    return ENUM(
        py_enum,
        name=name,
        schema=APP_SCHEMA,
        create_type=False,
        values_callable=lambda e: [m.value for m in e],
        validate_strings=True,
    )


source_kind_enum = _pg_enum(SourceKind, "source_kind")
source_status_enum = _pg_enum(SourceStatus, "source_status")
concept_status_enum = _pg_enum(ConceptStatus, "concept_status")
relation_type_enum = _pg_enum(RelationType, "relation_type")
edge_origin_enum = _pg_enum(EdgeOrigin, "edge_origin")
card_type_enum = _pg_enum(CardType, "card_type")
card_status_enum = _pg_enum(CardStatus, "card_status")
job_status_enum = _pg_enum(JobStatus, "job_status")

ALL_ENUMS: tuple[ENUM, ...] = (
    source_kind_enum,
    source_status_enum,
    concept_status_enum,
    relation_type_enum,
    edge_origin_enum,
    card_type_enum,
    card_status_enum,
    job_status_enum,
)


# ------------------------------------------------------------------------------------- helpers
def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def _created_at() -> Mapped[dt.datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))


def _user_fk(nullable: bool = False) -> Any:
    return mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.users.id", ondelete="CASCADE"),
        nullable=nullable,
    )


# -------------------------------------------------------------------------------------- tables
class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "daily_new_card_limit BETWEEN 0 AND 200", name="daily_new_card_limit_range"
        ),
        CheckConstraint("desired_retention BETWEEN 0.70 AND 0.97", name="desired_retention_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)  # = auth sub
    email: Mapped[str] = mapped_column(Text, nullable=False)
    timezone: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'America/New_York'")
    )
    daily_new_card_limit: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("20")
    )
    desired_retention: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), nullable=False, server_default=text("0.90")
    )
    created_at: Mapped[dt.datetime] = _created_at()
    deleted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class Goal(Base):
    __tablename__ = "goals"
    __table_args__ = (
        CheckConstraint("length(title) BETWEEN 3 AND 200", name="title_length"),
        CheckConstraint("length(description) <= 2000", name="description_length"),
        Index("ix_goals_user_id", "user_id"),
        Index(
            "goals_one_active",
            "user_id",
            unique=True,
            postgresql_where=text("is_active"),
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = _user_fk()
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    target_date: Mapped[dt.date | None] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    created_at: Mapped[dt.datetime] = _created_at()


class Source(Base):
    __tablename__ = "sources"
    __table_args__ = (
        Index(
            "sources_dedupe",
            "user_id",
            "content_hash",
            unique=True,
            postgresql_where=text("content_hash IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = _user_fk()
    kind: Mapped[SourceKind] = mapped_column(source_kind_enum, nullable=False)
    url: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    author: Mapped[str | None] = mapped_column(Text)
    raw_text: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str | None] = mapped_column(Text)
    char_count: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[SourceStatus] = mapped_column(
        source_status_enum, nullable=False, server_default=text("'queued'")
    )
    status_detail: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(Text)
    pipeline_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    concept_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    card_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_at: Mapped[dt.datetime] = _created_at()
    processed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


Index("ix_sources_user_id_created_at", Source.user_id, Source.created_at.desc())


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (
        UniqueConstraint("source_id", "ordinal", name="uq_chunks_source_id_ordinal"),
        Index("ix_chunks_user_id", "user_id"),
        Index(
            "chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index("chunks_tsv_gin", "tsv", postgresql_using="gin"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = _user_fk()
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app.sources.id", ondelete="CASCADE"), nullable=False
    )
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    start_char: Mapped[int] = mapped_column(Integer, nullable=False)
    end_char: Mapped[int] = mapped_column(Integer, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    tsv: Mapped[Any] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english'::regconfig, text)", persisted=True)
    )


class Concept(Base):
    __tablename__ = "concepts"
    __table_args__ = (
        CheckConstraint("importance BETWEEN 1 AND 5", name="importance_range"),
        Index("ix_concepts_user_id", "user_id"),
        Index("ix_concepts_definition_chunk_id", "definition_chunk_id"),
        Index(
            "concepts_unique_active",
            "user_id",
            "normalized_name",
            unique=True,
            postgresql_where=text("status = 'active'::app.concept_status"),
        ),
        Index(
            "concepts_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = _user_fk()
    name: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_name: Mapped[str] = mapped_column(Text, nullable=False)
    definition: Mapped[str] = mapped_column(Text, nullable=False)
    definition_chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app.chunks.id", ondelete="SET NULL")
    )
    importance: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("3"))
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    status: Mapped[ConceptStatus] = mapped_column(
        concept_status_enum, nullable=False, server_default=text("'active'")
    )
    merged_into_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app.concepts.id")
    )
    user_edited: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    created_at: Mapped[dt.datetime] = _created_at()
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class ConceptMention(Base):
    __tablename__ = "concept_mentions"
    __table_args__ = (
        PrimaryKeyConstraint("concept_id", "chunk_id", name="pk_concept_mentions"),
        Index("ix_concept_mentions_user_id_source_id", "user_id", "source_id"),
        Index("ix_concept_mentions_chunk_id", "chunk_id"),
    )

    concept_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app.concepts.id", ondelete="CASCADE"), nullable=False
    )
    chunk_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app.chunks.id", ondelete="CASCADE"), nullable=False
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app.sources.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = _user_fk()
    evidence_quote: Mapped[str] = mapped_column(Text, nullable=False)


class ConceptEdge(Base):
    __tablename__ = "concept_edges"
    __table_args__ = (
        CheckConstraint("from_concept_id <> to_concept_id", name="no_self_edge"),
        UniqueConstraint(
            "user_id",
            "from_concept_id",
            "to_concept_id",
            "relation",
            name="uq_concept_edges_user_id_from_concept_id_to_concept_id_relation",
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = _user_fk()
    from_concept_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app.concepts.id", ondelete="CASCADE"), nullable=False
    )
    to_concept_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app.concepts.id", ondelete="CASCADE"), nullable=False
    )
    relation: Mapped[RelationType] = mapped_column(relation_type_enum, nullable=False)
    origin: Mapped[EdgeOrigin] = mapped_column(edge_origin_enum, nullable=False)
    weight: Mapped[float] = mapped_column(REAL, nullable=False, server_default=text("1.0"))
    evidence_chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app.chunks.id", ondelete="SET NULL")
    )
    created_at: Mapped[dt.datetime] = _created_at()


class Card(Base):
    __tablename__ = "cards"
    __table_args__ = (
        Index("cards_due", "user_id", "status", "due"),
        Index("ix_cards_user_id_concept_id", "user_id", "concept_id"),
        Index("ix_cards_source_id", "source_id"),
        Index("ix_cards_chunk_id", "chunk_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = _user_fk()
    concept_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app.concepts.id", ondelete="SET NULL")
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app.sources.id", ondelete="CASCADE"), nullable=False
    )
    chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app.chunks.id", ondelete="SET NULL")
    )
    type: Mapped[CardType] = mapped_column(card_type_enum, nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[Any | None] = mapped_column(JSONB)
    correct_option: Mapped[int | None] = mapped_column(SmallInteger)
    explanation: Mapped[str | None] = mapped_column(Text)
    evidence_quote: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[CardStatus] = mapped_column(
        card_status_enum, nullable=False, server_default=text("'active'")
    )
    user_edited: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    prompt_version: Mapped[str] = mapped_column(Text, nullable=False)
    # FSRS state (mirrors fsrs.Card; AI_SPEC §6). 1 Learning, 2 Review, 3 Relearning.
    fsrs_state: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("1"))
    fsrs_step: Mapped[int | None] = mapped_column(SmallInteger)
    stability: Mapped[float | None] = mapped_column(Double)
    difficulty: Mapped[float | None] = mapped_column(Double)
    due: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    last_review: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    is_new: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[dt.datetime] = _created_at()


class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = (
        CheckConstraint("rating BETWEEN 1 AND 4", name="rating_range"),
        Index("ix_reviews_card_id", "card_id"),
        # One review per (user, Idempotency-Key): a double-submitted rating inserts once (AC4.4).
        Index(
            "reviews_idempotency",
            "user_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = _user_fk()
    card_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app.cards.id", ondelete="CASCADE"), nullable=False
    )
    rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    reviewed_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    mcq_selected: Mapped[int | None] = mapped_column(SmallInteger)
    mcq_correct: Mapped[bool | None] = mapped_column(Boolean)
    due_before: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    due_after: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    retrievability_before: Mapped[float | None] = mapped_column(Double)
    idempotency_key: Mapped[str | None] = mapped_column(Text)


Index("ix_reviews_user_id_reviewed_at", Review.user_id, Review.reviewed_at.desc())


class TutorThread(Base):
    __tablename__ = "tutor_threads"

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = _user_fk()
    title: Mapped[str | None] = mapped_column(Text)
    scope: Mapped[Any] = mapped_column(
        JSONB, nullable=False, server_default=text('\'{"type": "all"}\'::jsonb')
    )
    created_at: Mapped[dt.datetime] = _created_at()


Index("ix_tutor_threads_user_id_created_at", TutorThread.user_id, TutorThread.created_at.desc())


class TutorMessage(Base):
    __tablename__ = "tutor_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="role_valid"),
        Index("ix_tutor_messages_user_id", "user_id"),
        Index("ix_tutor_messages_thread_id_created_at", "thread_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    thread_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app.tutor_threads.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = _user_fk()
    role: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    segments: Mapped[Any | None] = mapped_column(JSONB)
    grounded: Mapped[bool | None] = mapped_column(Boolean)
    partial: Mapped[bool | None] = mapped_column(Boolean)
    retrieved: Mapped[Any | None] = mapped_column(JSONB)
    created_at: Mapped[dt.datetime] = _created_at()


class WeeklyReport(Base):
    __tablename__ = "weekly_reports"
    __table_args__ = (
        UniqueConstraint("user_id", "week_start", name="uq_weekly_reports_user_id_week_start"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = _user_fk()
    week_start: Mapped[dt.date] = mapped_column(Date, nullable=False)
    goal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app.goals.id", ondelete="SET NULL")
    )
    metrics: Mapped[Any] = mapped_column(JSONB, nullable=False)
    narrative: Mapped[Any | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'queued'"))
    created_at: Mapped[dt.datetime] = _created_at()


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("dedupe_key", name="uq_jobs_dedupe_key"),
        Index("jobs_poll", "status", "run_after"),
        Index("ix_jobs_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID | None] = _user_fk(nullable=True)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    dedupe_key: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[Any] = mapped_column(JSONB, nullable=False)
    status: Mapped[JobStatus] = mapped_column(
        job_status_enum, nullable=False, server_default=text("'queued'")
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    last_error: Mapped[str | None] = mapped_column(Text)
    run_after: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    created_at: Mapped[dt.datetime] = _created_at()
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class LlmCall(Base):
    """No FK to users or jobs by design (ARCHITECTURE §4): rows are deleted explicitly."""

    __tablename__ = "llm_calls"
    __table_args__ = (
        Index("ix_llm_calls_created_at", "created_at"),
        Index("ix_llm_calls_user_id_created_at", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_version: Mapped[str] = mapped_column(Text, nullable=False)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    cache_read_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    cost_usd_est: Mapped[Decimal | None] = mapped_column(Numeric(10, 6))
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = _created_at()


class Correction(Base):
    __tablename__ = "corrections"

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = _user_fk()
    entity_type: Mapped[str] = mapped_column(Text, nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    before: Mapped[Any | None] = mapped_column(JSONB)
    after: Mapped[Any | None] = mapped_column(JSONB)
    created_at: Mapped[dt.datetime] = _created_at()


Index("ix_corrections_user_id_created_at", Correction.user_id, Correction.created_at.desc())


class UsageDaily(Base):
    __tablename__ = "usage_daily"
    __table_args__ = (PrimaryKeyConstraint("user_id", "day", name="pk_usage_daily"),)

    user_id: Mapped[uuid.UUID] = _user_fk()
    day: Mapped[dt.date] = mapped_column(Date, nullable=False)
    sources_created: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    tutor_questions: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    report_generations: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )


class DeletedUser(Base):
    """Tombstone for a deleted account: blocks JIT re-provisioning from a still-valid token.

    Holds only the auth user id (no PII) and is not user data, so it is neither exported nor
    counted as "rows left" after deletion. Supabase never reuses auth user ids.
    """

    __tablename__ = "deleted_users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    deleted_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


# Every user-owned table, in FK-safe insert order. Used by export, account deletion checks and the
# RLS test. ``users`` itself is keyed by ``id``.
USER_OWNED_MODELS: tuple[type[Base], ...] = (
    Goal,
    Source,
    Chunk,
    Concept,
    ConceptMention,
    ConceptEdge,
    Card,
    Review,
    TutorThread,
    TutorMessage,
    WeeklyReport,
    Job,
    LlmCall,
    Correction,
    UsageDaily,
)
