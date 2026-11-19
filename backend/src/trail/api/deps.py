"""Shared FastAPI dependencies that read per-app singletons from ``app.state``."""

from __future__ import annotations

from fastapi import Request

from trail.ai.providers import (
    AIConfigurationError,
    EmbeddingProvider,
    LLMProvider,
    build_llm,
    get_embedding_provider,
)
from trail.config import Settings
from trail.errors import AppError
from trail.queue.base import JobQueue, build_job_queue
from trail.services.account import AuthAdmin, build_auth_admin


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_auth_admin(request: Request) -> AuthAdmin:
    state = request.app.state
    admin: AuthAdmin | None = getattr(state, "auth_admin", None)
    if admin is None:
        admin = build_auth_admin(state.settings)
        state.auth_admin = admin
    return admin


def get_job_queue(request: Request) -> JobQueue:
    state = request.app.state
    queue: JobQueue | None = getattr(state, "job_queue", None)
    if queue is None:
        queue = build_job_queue(state.settings)
        state.job_queue = queue
    return queue


def get_llm(request: Request) -> LLMProvider:
    """Built lazily (no client at import or startup); fake when AI_FAKE or ENV=test."""
    state = request.app.state
    llm: LLMProvider | None = getattr(state, "llm", None)
    if llm is None:
        try:
            llm = build_llm(state.settings)
        except AIConfigurationError as exc:
            raise _ai_unavailable() from exc
        state.llm = llm
    return llm


def get_embedder(request: Request) -> EmbeddingProvider:
    state = request.app.state
    embedder: EmbeddingProvider | None = getattr(state, "embedder", None)
    if embedder is None:
        try:
            embedder = get_embedding_provider(state.settings)
        except AIConfigurationError as exc:
            raise _ai_unavailable() from exc
        state.embedder = embedder
    return embedder


def _ai_unavailable() -> AppError:
    return AppError("ai_unavailable", "The tutor is temporarily unavailable.", 503)
