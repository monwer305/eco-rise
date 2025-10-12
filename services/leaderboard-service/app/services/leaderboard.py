from __future__ import annotations

import datetime as dt
from typing import Any, Dict, List, Tuple
from uuid import UUID

from sqlalchemy import asc, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cache import cache_clear, cache_get, cache_set
from app.config_utils import ConfigMapper
from app.db import get_session_factory
from app.logging_config import get_logger
from app.models import LeaderboardSnapshot, UserScore

log = get_logger(__name__)

GLOBAL_CACHE_KEY = "leaderboard:global"
MONTHLY_CACHE_KEY = "leaderboard:monthly"


async def increment_user_score(session: AsyncSession, user_id: UUID, points: int) -> UserScore:
    score = await session.get(UserScore, user_id)
    if score is None:
        score = UserScore(user_id=user_id, total_points=points, monthly_points=points)
        session.add(score)
    else:
        score.total_points += points
        score.monthly_points += points
    score.last_updated = dt.datetime.utcnow()
    await session.flush()
    return score


async def _query_leaderboard(
    session: AsyncSession,
    order_column,
    limit: int,
    offset: int,
) -> Tuple[List[Dict[str, Any]], int]:
    rank_column = func.rank().over(order_by=desc(order_column)).label("rank")
    stmt = (
        select(
            UserScore.user_id,
            UserScore.total_points,
            UserScore.monthly_points,
            rank_column,
        )
        .order_by(desc(order_column), asc(UserScore.user_id))
        .limit(limit)
        .offset(offset)
    )
    rows = (await session.execute(stmt)).all()

    total_stmt = select(func.count()).select_from(UserScore)
    total = (await session.execute(total_stmt)).scalar_one()

    results = [
        {
            "rank": row.rank,
            "user_id": str(row.user_id),
            "total_points": row.total_points,
            "monthly_points": row.monthly_points,
        }
        for row in rows
    ]
    return results, total


async def get_leaderboard(
    session: AsyncSession,
    board: str,
    limit: int,
    offset: int,
) -> Tuple[List[Dict[str, Any]], int]:
    settings = ConfigMapper.get()
    cache_key = GLOBAL_CACHE_KEY if board == "global" else MONTHLY_CACHE_KEY
    order_column = UserScore.total_points if board == "global" else UserScore.monthly_points

    if offset == 0 and limit <= settings.LEADERBOARD_PAGE_SIZE:
        cached = await cache_get(cache_key)
        if cached is not None:
            total = (await session.execute(select(func.count()).select_from(UserScore))).scalar_one()
            return cached[:limit], total

    results, total = await _query_leaderboard(session, order_column, limit, offset)
    if offset == 0 and len(results) <= settings.LEADERBOARD_PAGE_SIZE:
        await cache_set(cache_key, results, settings.CACHE_TTL_SECONDS)
    return results, total


async def refresh_leaderboard_cache() -> None:
    session_factory = get_session_factory()
    settings = ConfigMapper.get()
    top_n = settings.LEADERBOARD_PAGE_SIZE

    async with session_factory() as session:
        global_results, _ = await _query_leaderboard(session, UserScore.total_points, top_n, 0)
        monthly_results, _ = await _query_leaderboard(session, UserScore.monthly_points, top_n, 0)

        await cache_set(GLOBAL_CACHE_KEY, global_results, settings.CACHE_TTL_SECONDS)
        await cache_set(MONTHLY_CACHE_KEY, monthly_results, settings.CACHE_TTL_SECONDS)

        today = dt.date.today()
        snapshots = [
            LeaderboardSnapshot(
                snapshot_type="global",
                period_start=today.replace(day=1),
                period_end=today,
                data=global_results,
            ),
            LeaderboardSnapshot(
                snapshot_type="monthly",
                period_start=today.replace(day=1),
                period_end=today,
                data=monthly_results,
            ),
        ]
        session.add_all(snapshots)
        await session.commit()
        log.debug("Leaderboard cache refreshed", extra={"top_n": top_n})


async def clear_leaderboard_cache() -> None:
    await cache_clear(GLOBAL_CACHE_KEY, MONTHLY_CACHE_KEY)


async def process_score_update(user_id: UUID, points: int) -> None:
    session_factory = get_session_factory()
    async with session_factory() as session:
        await increment_user_score(session, user_id, points)
        await session.commit()

    await refresh_leaderboard_cache()
