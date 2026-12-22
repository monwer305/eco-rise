from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config_utils import ConfigMapper
from app.core.security import GENERIC_AUTH_ERROR
from app.db import get_session
from app.schemas import ScoreUpdateRequest, ScoreUpdateResponse
from app.services.leaderboard import increment_user_score, refresh_leaderboard_cache

router = APIRouter(tags=["internal"])


@router.post("/leaderboard/update", response_model=ScoreUpdateResponse, status_code=status.HTTP_201_CREATED)
async def update_leaderboard(
    payload: ScoreUpdateRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
) -> ScoreUpdateResponse:
    settings = ConfigMapper.get()
    secret = request.headers.get("X-Internal-Secret")
    if not settings.INTERNAL_SECRET or secret != settings.INTERNAL_SECRET:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR)

    score = await increment_user_score(session, payload.user_id, payload.points)

    # Runs after the response is sent; FastAPI tracks it (a bare create_task could be
    # garbage-collected, and its errors would be lost).
    background_tasks.add_task(refresh_leaderboard_cache)

    return ScoreUpdateResponse(
        user_id=payload.user_id,
        new_total_points=score.total_points,
        new_monthly_points=score.monthly_points,
        last_updated=score.last_updated,
    )
