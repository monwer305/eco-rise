"""Endpoints that combine several services."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.deps import require_bearer
from app.logging_config import get_gateway_logger
from app.services.activity import ActivityClient
from app.services.auth import AuthClient
from app.services.leaderboard import LeaderboardClient
from app.services.registry import get_activity_client, get_auth_client, get_leaderboard_client

router = APIRouter(tags=["gateway"])
log = get_gateway_logger(__name__)


@router.get("/me/summary", dependencies=[Depends(require_bearer)], summary="Profile, stats and rank in one call")
async def get_summary(
    request: Request,
    auth: AuthClient = Depends(get_auth_client),
    activity: ActivityClient = Depends(get_activity_client),
    leaderboard: LeaderboardClient = Depends(get_leaderboard_client),
) -> dict[str, Any]:
    """Calls the three services concurrently.

    The profile is required: its error (e.g. 401 for a bad token) is the response. Stats and
    rank are optional: if their service fails, the field is null and listed in ``unavailable``,
    so one slow or broken service doesn't take the whole page down.
    """

    profile, stats, rank = await asyncio.gather(
        auth.verify(request),
        activity.my_stats(request),
        leaderboard.me(request),
        return_exceptions=True,
    )
    if isinstance(profile, BaseException):
        raise profile

    unavailable: list[str] = []
    parts: dict[str, Any] = {}
    for name, result in (("activity_stats", stats), ("leaderboard", rank)):
        if isinstance(result, HTTPException):
            log.warning("Summary part unavailable", extra={"part": name, "status": result.status_code})
            unavailable.append(name)
            parts[name] = None
        elif isinstance(result, BaseException):
            raise result
        else:
            parts[name] = result
    return {"profile": profile, **parts, "unavailable": unavailable}
