from __future__ import annotations

import hmac

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config_utils import ConfigMapper
from app.core.security import GENERIC_AUTH_ERROR
from app.db import get_session
from app.schemas import ScoreUpdateRequest, ScoreUpdateResponse
from app.services.leaderboard import invalidate_leaderboard_cache, record_score_event

router = APIRouter(tags=["internal"])


@router.post(
    "/leaderboard/update",
    response_model=ScoreUpdateResponse,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "Duplicate event_id; already applied, nothing changed"}},
)
async def update_leaderboard(
    payload: ScoreUpdateRequest,
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
) -> ScoreUpdateResponse:
    settings = ConfigMapper.get()
    secret = request.headers.get("X-Internal-Secret", "")
    if not settings.INTERNAL_SECRET or not hmac.compare_digest(secret, settings.INTERNAL_SECRET):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR)

    result = await record_score_event(
        session,
        event_id=payload.event_id,
        user_id=payload.user_id,
        points=payload.points,
        occurred_at=payload.occurred_at,
        source=payload.source,
        activity_id=payload.activity_id,
        impact=payload.impact,
    )

    if result.applied:
        # Runs after the response (and after get_session commits).
        background_tasks.add_task(invalidate_leaderboard_cache)
    else:
        response.status_code = status.HTTP_200_OK

    return ScoreUpdateResponse(
        user_id=result.user_id,
        new_total_points=result.total_points,
        new_monthly_points=result.monthly_points,
        last_updated=result.last_updated,
        applied=result.applied,
    )
