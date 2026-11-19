"""``/api/v1/me``: profile, settings, export and account deletion. Thin: logic is in
``services/account.py``."""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Body, Depends, Response
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from trail.api.deps import get_auth_admin
from trail.api.schemas.me import DeleteAccountRequest, MeResponse, MeUpdate
from trail.auth import CurrentUser, TokenClaims, get_current_user, get_verified_claims
from trail.db.session import SessionFactory, get_session, get_session_factory
from trail.errors import ErrorEnvelope
from trail.services import account
from trail.services.account import AuthAdmin

router = APIRouter(
    prefix="/me",
    tags=["me"],
    responses={401: {"model": ErrorEnvelope}},
)


@router.get("", response_model=MeResponse)
async def get_me(
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MeResponse:
    return MeResponse.model_validate(await account.get_profile(session, user.id))


@router.patch("", response_model=MeResponse, responses={422: {"model": ErrorEnvelope}})
async def patch_me(
    body: MeUpdate,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MeResponse:
    updated = await account.update_settings(session, user.id, body.changes())
    return MeResponse.model_validate(updated)


@router.get(
    "/export",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/json": {}}, "description": "JSON export"}},
)
async def export_me(
    user: CurrentUser = Depends(get_current_user),
    session_factory: SessionFactory = Depends(get_session_factory),
) -> StreamingResponse:
    filename = f"trail-export-{dt.datetime.now(dt.UTC):%Y%m%d}.json"
    return StreamingResponse(
        account.stream_export(session_factory, user.id),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.delete(
    "",
    status_code=204,
    response_class=Response,
    responses={
        422: {"model": ErrorEnvelope},
        502: {"model": ErrorEnvelope},
        503: {"model": ErrorEnvelope},
    },
)
async def delete_me(
    body: DeleteAccountRequest = Body(...),
    # Verified claims, not CurrentUser: a retry after a partial failure (502) comes from an
    # already-tombstoned account, which CurrentUser would reject.
    claims: TokenClaims = Depends(get_verified_claims),
    session: AsyncSession = Depends(get_session),
    admin: AuthAdmin = Depends(get_auth_admin),
) -> Response:
    await account.delete_account(session, admin, claims.sub)
    return Response(status_code=204)
