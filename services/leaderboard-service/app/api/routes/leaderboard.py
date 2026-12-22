from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config_utils import ConfigMapper
from app.core.security import GENERIC_AUTH_ERROR, get_token_payload
from app.db import get_session
from app.schemas import LeaderboardEntry, LeaderboardResponse, UserLeaderboardSummary
from app.services.leaderboard import get_leaderboard, get_user_position

router = APIRouter(tags=["leaderboard"])


def _pagination_defaults(limit: int | None) -> int:
    settings = ConfigMapper.get()
    return limit or settings.LEADERBOARD_PAGE_SIZE


@router.get("/global", response_model=LeaderboardResponse)
async def global_leaderboard(
    limit: int | None = Query(None, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> LeaderboardResponse:
    effective_limit = _pagination_defaults(limit)
    results, total = await get_leaderboard(session, "global", effective_limit, offset)
    entries = [LeaderboardEntry(**item) for item in results]
    return LeaderboardResponse(results=entries, total=total)


@router.get("/monthly", response_model=LeaderboardResponse)
async def monthly_leaderboard(
    limit: int | None = Query(None, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> LeaderboardResponse:
    effective_limit = _pagination_defaults(limit)
    results, total = await get_leaderboard(session, "monthly", effective_limit, offset)
    entries = [LeaderboardEntry(**item) for item in results]
    return LeaderboardResponse(results=entries, total=total)


@router.get("/me", response_model=UserLeaderboardSummary)
async def my_leaderboard_position(
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> UserLeaderboardSummary:
    try:
        user_id = uuid.UUID(str(payload.get("sub")))
    except (ValueError, TypeError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR)

    position = await get_user_position(session, user_id)
    return UserLeaderboardSummary(
        user_id=user_id,
        rank_global=position.rank_global,
        rank_monthly=position.rank_monthly,
        total_points=position.total_points,
        monthly_points=position.monthly_points,
    )
