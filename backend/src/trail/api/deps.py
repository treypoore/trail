"""Shared FastAPI dependencies that read per-app singletons from ``app.state``."""

from __future__ import annotations

from fastapi import Request

from trail.config import Settings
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
