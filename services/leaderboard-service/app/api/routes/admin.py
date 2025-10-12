from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends

from app.core.security import require_super_admin
from app.schemas import RecalculateResponse
from app.services.leaderboard import refresh_leaderboard_cache

router = APIRouter(tags=["admin"])


@router.post("/leaderboard/recalculate", response_model=RecalculateResponse)
async def recalculate(_: dict = Depends(require_super_admin)) -> RecalculateResponse:
    asyncio.create_task(refresh_leaderboard_cache())
    return RecalculateResponse()
