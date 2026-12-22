from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends

from app.core.security import require_super_admin
from app.schemas import RecalculateResponse
from app.services.leaderboard import refresh_leaderboard_cache

router = APIRouter(tags=["admin"])


@router.post("/leaderboard/recalculate", response_model=RecalculateResponse)
async def recalculate(
    background_tasks: BackgroundTasks,
    _: dict = Depends(require_super_admin),
) -> RecalculateResponse:
    background_tasks.add_task(refresh_leaderboard_cache, snapshot=True)
    return RecalculateResponse()
