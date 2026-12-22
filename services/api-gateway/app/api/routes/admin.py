"""Admin endpoints of auth and leaderboard (roles are checked by those services)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import require_bearer
from app.api.routes._forwarding import JSON_BODY
from app.services.auth import AuthClient
from app.services.leaderboard import LeaderboardClient
from app.services.registry import get_auth_client, get_leaderboard_client

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_bearer)])


@router.get("/users", summary="List users (admin)")
async def list_users(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/admin/users")


@router.patch("/users/{user_id}/roles", openapi_extra=JSON_BODY, summary="Change a user's role (super admin)")
async def update_user_role(
    user_id: UUID, request: Request, auth: AuthClient = Depends(get_auth_client)
) -> Response:
    return await auth.forward(request, f"/admin/users/{user_id}/roles")


@router.post("/leaderboard/recalculate", summary="Rebuild leaderboard caches and snapshot (super admin)")
async def recalculate(request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)) -> Response:
    return await svc.forward(request, "/admin/leaderboard/recalculate")
