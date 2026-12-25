"""Recent activity on Together: groups of people who did the same thing lately, never individuals.

Each group is (activity, window) with the number of different people in it: ``last_hour`` holds
events 10 to 70 minutes old, ``earlier`` 70 minutes to 24 hours old. Events newer than 10 minutes
are left out, and a group shows only with at least ``COMMUNITY_RECENT_MIN_PEOPLE`` people, so
nobody can be picked out by logging and watching the list. No ids, times, impact or points.

Read from ``score_events`` by ``occurred_at`` (``ix_score_events_occurred_at``). A deleted
person's events carry one random stand-in id (ADR 0007, ``user_data.py``), so they still count
once per group and link to nobody. The answer is the same for everyone: one copy (the longest
list) is kept in-process for ``CACHE_SECONDS``; a failed query stores nothing.
"""

from __future__ import annotations

import datetime as dt
import time
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import case, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config_utils import ConfigMapper
from app.models import ScoreEvent, utcnow

DELAY = dt.timedelta(minutes=10)
LAST_HOUR_END = dt.timedelta(minutes=70)
EARLIER_END = dt.timedelta(hours=24)
DEFAULT_LIMIT = 10
MAX_LIMIT = 20
CACHE_SECONDS = 60.0

LAST_HOUR = "last_hour"
EARLIER = "earlier"


@dataclass(frozen=True)
class RecentGroup:
    activity_id: UUID
    people: int
    window: str


_cache: tuple[float, list[RecentGroup]] | None = None


def clear_cache() -> None:
    global _cache  # pylint: disable=global-statement
    _cache = None


async def recent_groups(
    session: AsyncSession, now: dt.datetime | None = None
) -> list[RecentGroup]:
    """Up to MAX_LIMIT groups: ``last_hour`` first, then ``earlier``; by activity_id in each.

    Bounds on ``occurred_at``: last_hour = (now-70m, now-10m], earlier = (now-24h, now-70m].
    """
    now = now or utcnow()
    events = (
        select(
            ScoreEvent.activity_id,
            ScoreEvent.user_id,
            case(
                (ScoreEvent.occurred_at > now - LAST_HOUR_END, literal(0)),
                else_=literal(1),
            ).label("w"),
        )
        .where(
            ScoreEvent.activity_id.is_not(None),
            ScoreEvent.occurred_at > now - EARLIER_END,
            ScoreEvent.occurred_at <= now - DELAY,
        )
        .subquery()
    )
    people = func.count(func.distinct(events.c.user_id))
    rows = (
        await session.execute(
            select(events.c.activity_id, events.c.w, people.label("people"))
            .group_by(events.c.activity_id, events.c.w)
            .having(people >= ConfigMapper.get().COMMUNITY_RECENT_MIN_PEOPLE)
            .order_by(events.c.w, events.c.activity_id)
            .limit(MAX_LIMIT)
        )
    ).all()
    return [
        RecentGroup(r.activity_id, int(r.people), LAST_HOUR if r.w == 0 else EARLIER)
        for r in rows
    ]


async def cached_recent_groups(session: AsyncSession, limit: int) -> list[RecentGroup]:
    global _cache  # pylint: disable=global-statement
    clock = time.monotonic()
    if _cache is None or _cache[0] <= clock:
        groups = await recent_groups(session)  # raises before anything is stored
        _cache = (clock + CACHE_SECONDS, groups)
    return _cache[1][:limit]
