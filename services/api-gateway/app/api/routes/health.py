from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.api.schemas.gateway import Health, Readiness
from app.config_utils import ConfigMapper
from app.services.activity import ActivityClient
from app.services.auth import AuthClient
from app.services.leaderboard import LeaderboardClient
from app.services.registry import get_activity_client, get_auth_client, get_leaderboard_client

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    response_model=None,  # documented only (responses=), returned as is
    responses={200: {"model": Health, "description": "The gateway process is up"}},
    summary="Liveness: the gateway process is up",
)
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get(
    "/health/ready",
    responses={
        200: {"model": Readiness, "description": "Every service answers (`ok`)"},
        503: {"model": Readiness, "description": "At least one doesn't (`degraded`)"},
    },
    summary="Readiness: every downstream service answers its health check",
)
async def ready(
    auth: AuthClient = Depends(get_auth_client),
    activity: ActivityClient = Depends(get_activity_client),
    leaderboard: LeaderboardClient = Depends(get_leaderboard_client),
) -> JSONResponse:
    settings = ConfigMapper.get()
    timeout = settings.READINESS_TIMEOUT_SECONDS
    checks = await asyncio.gather(
        auth.is_healthy(settings.AUTH_HEALTH_PATH, timeout),
        activity.is_healthy(settings.ACTIVITY_HEALTH_PATH, timeout),
        leaderboard.is_healthy(settings.LEADERBOARD_HEALTH_PATH, timeout),
    )
    services = {name: "ok" if healthy else "unavailable" for name, healthy in zip(("auth", "activity", "leaderboard"), checks)}
    ready_ = all(checks)
    return JSONResponse(
        status_code=200 if ready_ else 503,
        content={"status": "ok" if ready_ else "degraded", "services": services},
    )
