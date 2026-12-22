"""Shared "together" counters (public), passed through to leaderboard-service's /community.

People appear only as counts. An optional bearer token makes `others` leave the caller out;
cheering needs one.
Order matters: /activities before /activities/{activity_id}.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import require_bearer
from app.services.leaderboard import LeaderboardClient
from app.services.registry import get_leaderboard_client

router = APIRouter(prefix="/community", tags=["community"])


@router.get("/impact", summary="Everyone together: people, logs and impact (period=today|week|month|all)")
async def impact(request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)) -> Response:
    return await svc.forward(request, "/community/impact")


@router.get("/activities", summary="Per activity, most people first (period, limit, offset)")
async def activities(request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)) -> Response:
    return await svc.forward(request, "/community/activities")


@router.get(
    "/activities/{activity_id}",
    summary="One activity: people, others (with a token), logs and impact (period)",
)
async def activity(
    activity_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/community/activities/{activity_id}")


@router.post(
    "/activities/{activity_id}/cheers",
    dependencies=[Depends(require_bearer)],
    summary="Cheer everyone who did this activity today (once a day; again is a no-op)",
    description=(
        "Returns today's counters for the activity, with `cheers` and `cheered: true`. "
        "404 `nothing_to_cheer` when nobody has logged it today."
    ),
)
async def cheer(
    activity_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/community/activities/{activity_id}/cheers")


@router.delete(
    "/activities/{activity_id}/cheers",
    dependencies=[Depends(require_bearer)],
    summary="Take back today's cheer for this activity",
)
async def uncheer(
    activity_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/community/activities/{activity_id}/cheers")
