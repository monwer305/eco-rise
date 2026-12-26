"""The last full week, worked out from the events each time (ADR 0015)."""
# pylint: disable=not-callable

from __future__ import annotations

import asyncio
import datetime as dt
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import Numeric, and_, cast, desc, func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.enums import IMPACT_METRICS
from eco_common.errors import api_error

from app.cache import cache_get, cache_set
from app.db import get_session_factory
from app.logging_config import get_logger
from app.milestones.service import shared_milestones
from app.models import ScoreEvent, utcnow
from app.services.community import _impact, cheers_received_between
from app.story.schemas import MIN_PEOPLE, Story, StoryActivity, StoryMilestone, StoryPart, StoryTogether, StoryWeek

log = get_logger(__name__)

SETTLE = dt.timedelta(hours=1)  # events come through an outbox: the week switches on Monday at 01:00 UTC
TOP_ACTIVITIES = 3
CACHE_KEY = "story:together:v1:{}"  # and the week's Monday; a new version for another shape or floor
CACHE_SECONDS = 300
# A count takes well under a second; one that takes this long hangs, and mustn't hold up later requests
COUNT_TIMEOUT_SECONDS = 10.0
_counting: dict[str, asyncio.Task[StoryTogether | None]] = {}  # by cache key, only while it runs


def last_full_week(now: dt.datetime) -> StoryWeek:
    settled = (now.astimezone(dt.UTC) - SETTLE).date()
    monday = settled - dt.timedelta(days=settled.weekday())
    return StoryWeek(starts_on=monday - dt.timedelta(days=7), ends_on=monday - dt.timedelta(days=1))


def _in_week(week: StoryWeek) -> Any:
    """The events both parts count: accepted in the week, and of an activity."""
    start, at = dt.datetime.combine(week.starts_on, dt.time(), dt.UTC), ScoreEvent.occurred_at
    return and_(at >= start, at < start + dt.timedelta(days=7), ScoreEvent.activity_id.is_not(None))


def _sums() -> list[Any]:
    return [func.sum(cast(ScoreEvent.impact[m].astext, Numeric)).label(m) for m in IMPACT_METRICS]


async def _count_together(session: AsyncSession, week: StoryWeek) -> StoryTogether | None:
    """One statement, so the numbers agree. What too few people are behind stops here."""
    each = (  # one row per person and activity
        select(ScoreEvent.activity_id, ScoreEvent.user_id, func.count().label("logs"), *_sums())
        .where(_in_week(week))
        .group_by(ScoreEvent.activity_id, ScoreEvent.user_id)
        .subquery()
    )
    everyone = func.grouping(each.c.activity_id) == 1
    people = func.count(each.c.user_id.distinct())
    query = (
        select(
            each.c.activity_id, people.label("people"), func.sum(each.c.logs).label("logs"),
            *(func.sum(each.c[m]).label(m) for m in IMPACT_METRICS),
            *(people.filter(each.c[m] > 0).label(f"{m}_people") for m in IMPACT_METRICS),
        )
        .group_by(func.grouping_sets(tuple_(), each.c.activity_id))
        .having(or_(everyone, people >= MIN_PEOPLE))
        .order_by(desc(everyone), desc("people"), each.c.activity_id)
        .limit(1 + TOP_ACTIVITIES)
    )
    total, *activities = (await session.execute(query)).all()
    if total.people < MIN_PEOPLE:
        return None
    return StoryTogether(
        people=total.people, logs=total.logs,
        impact={m: value for m, value in _impact(total).items() if getattr(total, f"{m}_people") >= MIN_PEOPLE},
        activities=[StoryActivity(activity_id=row.activity_id, people=row.people) for row in activities],
    )


async def _count_and_keep(key: str, week: StoryWeek) -> StoryTogether | None:
    async with get_session_factory()() as session:  # its own: it may outlive the request that started it
        together = await _count_together(session, week)
    await cache_set(key, {"together": together and together.model_dump(mode="json")}, CACHE_SECONDS)
    return together


async def _together(week: StoryWeek) -> StoryTogether | None:
    """Kept, or from one count at a time: whoever comes during a count waits for its result."""
    key = CACHE_KEY.format(week.starts_on)
    kept = await cache_get(key)
    if isinstance(kept, dict) and "together" in kept:  # in an object, as null is an answer too
        try:
            return None if kept["together"] is None else StoryTogether.model_validate(kept["together"])
        except ValidationError:
            pass  # another shape: count again
    if (task := _counting.get(key)) is None:
        task = _counting[key] = asyncio.create_task(_count_and_keep(key, week))
        task.add_done_callback(lambda done: (_forget(key, done), done.cancelled() or done.exception()))
    await asyncio.wait({task}, timeout=COUNT_TIMEOUT_SECONDS)  # cancelling this request doesn't stop the count
    if task.done() and not task.cancelled():
        return task.result()
    # Forgotten without waiting for it to stop: on a dead connection psycopg hangs even when cancelled
    _forget(key, task)
    task.cancel()
    log.warning("The story's count took too long")
    raise api_error(503, "service_unavailable", "We couldn't load the story just now. Please try again")


def _forget(key: str, task: asyncio.Task[StoryTogether | None]) -> None:
    if _counting.get(key) is task:  # not a newer one
        del _counting[key]


async def _your_part(session: AsyncSession, week: StoryWeek, user_id: UUID) -> StoryPart | None:
    """The caller's own: never cached."""
    logs, activities = func.count(ScoreEvent.activity_id), func.count(ScoreEvent.activity_id.distinct())
    query = select(logs.label("logs"), activities.label("activities"), *_sums())
    row = (await session.execute(query.where(_in_week(week), ScoreEvent.user_id == user_id))).one()
    if not row.logs:
        return None
    return StoryPart(
        logs=row.logs, activities=row.activities, impact=_impact(row),
        cheers_received=await cheers_received_between(session, user_id, week.starts_on, week.ends_on) or None,
    )


async def weekly_story(session: AsyncSession, viewer: UUID) -> Story:
    week = last_full_week(utcnow())
    # First, before this session holds a connection: the count it may wait for needs one
    together = await _together(week)
    milestones = (await shared_milestones(session, viewer)).reached
    return Story(
        week=week,
        together=together,
        shared_milestones=[
            StoryMilestone(**m.model_dump()) for m in milestones if week.starts_on <= m.reached_on <= week.ends_on
        ],
        your_part=await _your_part(session, week, viewer),
    )
