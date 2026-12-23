"""Admin endpoints of auth and leaderboard (roles are checked by those services)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import require_bearer
from app.api.schemas import FORBIDDEN, UNAUTHORIZED, VALIDATION, error, json_body, responses
from app.api.schemas.auth import RoleUpdate, UserPage
from app.api.schemas.common import Message
from app.api.schemas.community import RecalculateResult
from app.api.schemas.params import EMAIL_FILTER, PAGE, ROLE_FILTER
from app.services.auth import AuthClient
from app.services.leaderboard import LeaderboardClient
from app.services.registry import get_auth_client, get_leaderboard_client

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_bearer)])
ADMIN = {**UNAUTHORIZED, **FORBIDDEN}


@router.get(
    "/users",
    openapi_extra={"parameters": [EMAIL_FILTER, ROLE_FILTER, *PAGE]},
    responses=responses(200, UserPage, "Matching users, newest first", {**ADMIN, **VALIDATION}),
    summary="List users (admin)",
)
async def list_users(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/admin/users")


@router.patch(
    "/users/{user_id}/roles",
    openapi_extra=json_body(RoleUpdate),
    responses=responses(
        200,
        Message,
        "`Role updated`",
        {
            **ADMIN,
            404: error("No such user (`not_found`)"),
            409: error(
                "The user is the only active super admin and the new role isn't super_admin "
                "(`last_super_admin`): make someone else a super admin first"
            ),
            **VALIDATION,
        },
    ),
    summary="Change a user's role (super admin)",
)
async def update_user_role(
    user_id: UUID, request: Request, auth: AuthClient = Depends(get_auth_client)
) -> Response:
    return await auth.forward(request, f"/admin/users/{user_id}/roles")


@router.post(
    "/leaderboard/recalculate",
    responses=responses(200, RecalculateResult, "The rebuild has started", ADMIN),
    summary="Rebuild leaderboard caches and snapshot (super admin)",
)
async def recalculate(request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)) -> Response:
    return await svc.forward(request, "/admin/leaderboard/recalculate")
