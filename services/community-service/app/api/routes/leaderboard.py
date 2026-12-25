from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.pagination import Page, PageParams

from app.core.security import GENERIC_AUTH_ERROR, get_token_payload
from app.db import get_session
from app.schemas import CommunityExport, LeaderboardEntry, UserLeaderboardSummary
from app.services.profiles import with_names
from app.services.leaderboard import get_leaderboard, get_user_position
from app.services.user_data import export_user_data

router = APIRouter(tags=["leaderboard"])


async def _board(session: AsyncSession, board: str, page: PageParams) -> Page[LeaderboardEntry]:
    results, total = await get_leaderboard(session, board, page.limit, page.offset)
    # Names are added after the cache, so a privacy change never waits for the board's TTL.
    return Page.of([LeaderboardEntry(**item) for item in await with_names(results)], total, page)


@router.get("/global", response_model=Page[LeaderboardEntry])
async def global_leaderboard(
    page: PageParams = Depends(), session: AsyncSession = Depends(get_session)
) -> Page[LeaderboardEntry]:
    return await _board(session, "global", page)


@router.get("/monthly", response_model=Page[LeaderboardEntry])
async def monthly_leaderboard(
    page: PageParams = Depends(), session: AsyncSession = Depends(get_session)
) -> Page[LeaderboardEntry]:
    return await _board(session, "monthly", page)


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


@router.get("/me/export", response_model=CommunityExport)
async def export_my_data(
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> CommunityExport:
    """Everything kept here about the caller (GDPR export): their score row, every score event,
    the days and activities they were counted in, and their cheers."""
    try:
        user_id = uuid.UUID(str(payload.get("sub")))
    except (ValueError, TypeError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR)
    return CommunityExport.model_validate(await export_user_data(session, user_id), from_attributes=True)
