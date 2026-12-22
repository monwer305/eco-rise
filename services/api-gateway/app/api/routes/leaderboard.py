"""Leaderboards, passed through to leaderboard-service (its /internal routes are never exposed)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import require_bearer
from app.services.leaderboard import LeaderboardClient
from app.services.registry import get_leaderboard_client

router = APIRouter(prefix="/leaderboard", tags=["leaderboard"])


@router.get("/global", summary="All-time leaderboard (limit, offset)")
async def global_board(request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)) -> Response:
    return await svc.forward(request, "/leaderboard/global")


@router.get("/monthly", summary="This month's leaderboard (limit, offset)")
async def monthly_board(request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)) -> Response:
    return await svc.forward(request, "/leaderboard/monthly")


@router.get("/me", dependencies=[Depends(require_bearer)], summary="My rank and points")
async def my_rank(request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)) -> Response:
    return await svc.forward(request, "/leaderboard/me")
