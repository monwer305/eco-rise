from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple
from uuid import UUID

from sqlalchemy import and_, asc, case, desc, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.cache import cache_clear, cache_get, cache_set
from app.circles.counting import count_log
from app.config_utils import ConfigMapper
from app.db import get_session_factory
from app.logging_config import get_logger
from app.models import LeaderboardSnapshot, ScoreEvent, UserScore, month_start, utcnow
from app.services.community import count_activity
from app.services.user_data import is_deleted, lock_user

log = get_logger(__name__)

GLOBAL_CACHE_KEY = "leaderboard:global"
MONTHLY_CACHE_KEY_PREFIX = "leaderboard:monthly:"
# Producers' clocks can drift; never let an event claim to come from the future.
MAX_CLOCK_SKEW = dt.timedelta(minutes=5)


def current_period() -> dt.date:
    return month_start(utcnow())


def monthly_cache_key(period: dt.date | None = None) -> str:
    return f"{MONTHLY_CACHE_KEY_PREFIX}{(period or current_period()).isoformat()}"


@dataclass(frozen=True)
class ScoreResult:
    user_id: UUID
    total_points: int
    monthly_points: int
    last_updated: dt.datetime
    applied: bool  # False when the event_id had already been applied


async def record_score_event(
    session: AsyncSession,
    *,
    event_id: UUID,
    user_id: UUID,
    points: int,
    occurred_at: dt.datetime | None = None,
    source: str = "activity_service",
    activity_id: UUID | None = None,
    impact: dict[str, float] | None = None,
    done_at: dt.datetime | None = None,
) -> ScoreResult:
    """Apply an award exactly once, atomically. Safe under concurrency and redelivery.

    1. Insert into score_events; a duplicate event_id inserts nothing, and we stop.
    2. Upsert user_scores in a single statement (no read-modify-write, so no lost updates).
       monthly_points restarts when the award's month is newer than the stored period; a late
       award for an older month adds to the total but leaves the current month alone.
       A 0-point event (an activity worth no points) leaves the scores alone.
    3. Count it in the person's circles (circles.counting.count_log, only with ``done_at``), then in
       the shared counters (community.count_activity), same transaction.

    An event for a deleted account (``deleted_users``, ADR 0007) is ignored like a duplicate:
    a late or replayed award must not bring them back. The per-person lock makes this safe
    against a deletion running at the same time.
    """

    now = utcnow()
    occurred = occurred_at or now
    if occurred.tzinfo is None:
        occurred = occurred.replace(tzinfo=dt.UTC)
    occurred = min(occurred, now + MAX_CLOCK_SKEW)

    await lock_user(session, user_id)
    if await is_deleted(session, user_id):
        log.info("Score event for a deleted account ignored", extra={"event_id": str(event_id)})
        return _result(None, user_id, applied=False)

    inserted = await session.scalar(
        pg_insert(ScoreEvent)
        .values(
            event_id=event_id,
            user_id=user_id,
            points=points,
            source=source,
            occurred_at=occurred,
            received_at=now,
            activity_id=activity_id,
            impact=impact or None,
        )
        .on_conflict_do_nothing(index_elements=[ScoreEvent.event_id])
        .returning(ScoreEvent.event_id)
    )
    if inserted is None:
        log.info("Duplicate score event ignored", extra={"event_id": str(event_id)})
        existing = await session.get(UserScore, user_id)
        return _result(existing, user_id, applied=False)

    # Before the shared counters: waiting for a circle must not hold up everyone's.
    if ConfigMapper.get().CIRCLES_ENABLED:
        await count_log(
            session, user_id, activity_id=activity_id, impact=impact or {}, done_at=done_at, occurred_at=occurred
        )
    if activity_id is not None:
        await count_activity(
            session, day=occurred.astimezone(dt.UTC).date(), activity_id=activity_id,
            user_id=user_id, impact=impact or {},
        )
    if points == 0:
        return _result(await session.get(UserScore, user_id), user_id, applied=True)

    period = month_start(occurred)
    insert_stmt = pg_insert(UserScore).values(
        user_id=user_id,
        total_points=points,
        monthly_points=points,
        monthly_period=period,
        last_updated=now,
    )
    new = insert_stmt.excluded
    upsert = insert_stmt.on_conflict_do_update(
        index_elements=[UserScore.user_id],
        set_={
            "total_points": UserScore.total_points + new.total_points,
            "monthly_points": case(
                (UserScore.monthly_period == new.monthly_period, UserScore.monthly_points + new.monthly_points),
                (UserScore.monthly_period > new.monthly_period, UserScore.monthly_points),
                else_=new.monthly_points,
            ),
            "monthly_period": func.greatest(UserScore.monthly_period, new.monthly_period),
            "last_updated": new.last_updated,
        },
    ).returning(
        UserScore.user_id,
        UserScore.total_points,
        UserScore.monthly_points,
        UserScore.monthly_period,
        UserScore.last_updated,
    )
    row = (await session.execute(upsert)).one()
    return ScoreResult(
        user_id=row.user_id,
        total_points=row.total_points,
        monthly_points=row.monthly_points if row.monthly_period == current_period() else 0,
        last_updated=row.last_updated,
        applied=True,
    )


def _result(score: UserScore | None, user_id: UUID, *, applied: bool) -> ScoreResult:
    if score is None:  # no points yet (only 0-point activities so far)
        return ScoreResult(user_id, 0, 0, utcnow(), applied)
    monthly = score.monthly_points if score.monthly_period == current_period() else 0
    return ScoreResult(user_id, score.total_points, monthly, score.last_updated, applied)


def _current_monthly_points(period: dt.date):
    """monthly_points, or 0 when the row's month is not the current one."""
    return case((UserScore.monthly_period == period, UserScore.monthly_points), else_=0)


async def _query_leaderboard(
    session: AsyncSession,
    board: str,
    limit: int,
    offset: int,
) -> Tuple[List[Dict[str, Any]], int]:
    period = current_period()
    monthly_points = _current_monthly_points(period)
    if board == "global":
        order_column = UserScore.total_points
        condition = UserScore.total_points > 0
    else:
        order_column = UserScore.monthly_points
        condition = and_(UserScore.monthly_period == period, UserScore.monthly_points > 0)

    rank_column = func.rank().over(order_by=desc(order_column)).label("rank")  # pylint: disable=not-callable
    stmt = (
        select(
            UserScore.user_id,
            UserScore.total_points,
            monthly_points.label("monthly_points"),
            rank_column,
        )
        .where(condition)
        .order_by(desc(order_column), asc(UserScore.user_id))
        .limit(limit)
        .offset(offset)
    )
    rows = (await session.execute(stmt)).all()
    total = (
        await session.execute(select(func.count()).select_from(UserScore).where(condition))  # pylint: disable=not-callable
    ).scalar_one()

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


def _cache_key(board: str) -> str:
    return GLOBAL_CACHE_KEY if board == "global" else monthly_cache_key()


async def get_leaderboard(
    session: AsyncSession,
    board: str,
    limit: int,
    offset: int,
) -> Tuple[List[Dict[str, Any]], int]:
    settings = ConfigMapper.get()
    cache_key = _cache_key(board)
    cacheable = offset == 0 and limit <= settings.LEADERBOARD_PAGE_SIZE

    if cacheable:
        cached = await cache_get(cache_key)
        if cached is not None:
            return cached["results"][:limit], cached["total"]

    if cacheable:
        # Cache the full first page once so any smaller `limit` can be served from it.
        results, total = await _query_leaderboard(session, board, settings.LEADERBOARD_PAGE_SIZE, 0)
        await cache_set(cache_key, {"results": results, "total": total}, settings.CACHE_TTL_SECONDS)
        return results[:limit], total
    return await _query_leaderboard(session, board, limit, offset)


@dataclass(frozen=True)
class UserPosition:
    total_points: int
    monthly_points: int
    rank_global: int | None
    rank_monthly: int | None


async def get_user_position(session: AsyncSession, user_id: UUID) -> UserPosition:
    """Rank = 1 + number of users strictly ahead (same tie semantics as SQL rank())."""

    score = await session.get(UserScore, user_id)
    if score is None or score.total_points <= 0:
        return UserPosition(0, 0, None, None)

    ahead_global = await session.scalar(
        select(func.count()).select_from(UserScore).where(UserScore.total_points > score.total_points)  # pylint: disable=not-callable
    )
    period = current_period()
    if score.monthly_period != period or score.monthly_points <= 0:
        return UserPosition(score.total_points, 0, ahead_global + 1, None)

    ahead_monthly = await session.scalar(
        select(func.count())  # pylint: disable=not-callable
        .select_from(UserScore)
        .where(UserScore.monthly_period == period, UserScore.monthly_points > score.monthly_points)
    )
    return UserPosition(score.total_points, score.monthly_points, ahead_global + 1, ahead_monthly + 1)


async def invalidate_leaderboard_cache() -> None:
    """Cheap: called after every applied award. Readers repopulate on the next request."""
    await cache_clear(GLOBAL_CACHE_KEY, monthly_cache_key())


async def refresh_leaderboard_cache(*, snapshot: bool = False) -> None:
    """Recompute the top-N boards into the cache; with snapshot=True also persist them.

    Snapshots are written only for explicit rebuilds (admin recalculate), not per award:
    writing two rows on every score update grew the table without bound.
    """

    session_factory = get_session_factory()
    settings = ConfigMapper.get()
    top_n = settings.LEADERBOARD_PAGE_SIZE

    async with session_factory() as session:
        global_results, global_total = await _query_leaderboard(session, "global", top_n, 0)
        monthly_results, monthly_total = await _query_leaderboard(session, "monthly", top_n, 0)

        await cache_set(
            GLOBAL_CACHE_KEY, {"results": global_results, "total": global_total}, settings.CACHE_TTL_SECONDS
        )
        await cache_set(
            monthly_cache_key(),
            {"results": monthly_results, "total": monthly_total},
            settings.CACHE_TTL_SECONDS,
        )

        if snapshot:
            today = utcnow().date()
            session.add_all(
                [
                    LeaderboardSnapshot(
                        snapshot_type="global",
                        period_start=None,
                        period_end=today,
                        data=global_results,
                    ),
                    LeaderboardSnapshot(
                        snapshot_type="monthly",
                        period_start=current_period(),
                        period_end=today,
                        data=monthly_results,
                    ),
                ]
            )
            await session.commit()
        log.debug("Leaderboard cache refreshed", extra={"top_n": top_n, "snapshot": snapshot})


async def clear_leaderboard_cache() -> None:
    await invalidate_leaderboard_cache()


async def process_score_update(
    *,
    event_id: UUID,
    user_id: UUID,
    points: int,
    occurred_at: dt.datetime | None = None,
    source: str = "activity_service",
    activity_id: UUID | None = None,
    impact: dict[str, float] | None = None,
    done_at: dt.datetime | None = None,
) -> ScoreResult:
    """Apply one award in its own transaction (used by the RabbitMQ consumer)."""

    session_factory = get_session_factory()
    async with session_factory() as session:
        result = await record_score_event(
            session,
            event_id=event_id,
            user_id=user_id,
            points=points,
            occurred_at=occurred_at,
            source=source,
            activity_id=activity_id,
            impact=impact,
            done_at=done_at,
        )
        await session.commit()

    if result.applied:
        await invalidate_leaderboard_cache()
    return result
