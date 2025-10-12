from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

# pylint: disable=not-callable

from app.config_utils import ConfigMapper
from app.core.security import GENERIC_AUTH_ERROR, get_token_payload
from app.db import get_session
from app.models import UserScore
from app.schemas import LeaderboardEntry, LeaderboardResponse, UserLeaderboardSummary
from app.services.leaderboard import get_leaderboard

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
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR) from exc

    ranking_subquery = (
        select(
            UserScore.user_id.label("user_id"),
            UserScore.total_points.label("total_points"),
            UserScore.monthly_points.label("monthly_points"),
            func.rank().over(order_by=desc(UserScore.total_points)).label(
                "rank_global"
            ),  # type: ignore[attr-defined]  # pylint: disable=not-callable
            func.rank().over(order_by=desc(UserScore.monthly_points)).label(
                "rank_monthly"
            ),  # type: ignore[attr-defined]  # pylint: disable=not-callable
        )
    ).subquery()

    stmt = (
        select(
            ranking_subquery.c.user_id,
            ranking_subquery.c.total_points,
            ranking_subquery.c.monthly_points,
            ranking_subquery.c.rank_global,
            ranking_subquery.c.rank_monthly,
        )
        .where(ranking_subquery.c.user_id == user_id)
    )
    row = (await session.execute(stmt)).first()

    if row is None:
        return UserLeaderboardSummary(
            user_id=user_id,
            rank_global=None,
            rank_monthly=None,
            total_points=0,
            monthly_points=0,
        )

    data = row._mapping  # type: ignore[attr-defined]  # pylint: disable=protected-access
    return UserLeaderboardSummary(
        user_id=user_id,
        rank_global=data["rank_global"],
        rank_monthly=data["rank_monthly"],
        total_points=data["total_points"],
        monthly_points=data["monthly_points"],
    )
