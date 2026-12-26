"""Shared "together" counters: how many people did what, and what it adds up to.

The product's core (docs/product.md): show people they're not alone. Counters are built from
the same events as the scores, in the same transaction, only for new events (see
leaderboard.record_score_event), so a redelivered event never counts twice.

Days are UTC days for now; per-user time zones are a later refinement (docs/roadmap.md).
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import Select, and_, desc, func, select, true
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.enums import IMPACT_METRICS

from app.models import ActivityDailyCheer, ActivityDailyPerson, ActivityDailyTotal, ScoreEvent, utcnow
from app.services.small_groups import min_people

# Mirrors activity-service's per-log cap; anything bigger is a bug or abuse, not a bike ride.
MAX_IMPACT_PER_EVENT = 10_000.0


class Period(StrEnum):
    TODAY = "today"
    WEEK = "week"  # since Monday (UTC)
    MONTH = "month"
    ALL = "all"


class InvalidImpact(ValueError):
    pass


def clean_impact(raw: Any) -> dict[str, float]:
    """Validate an event's impact: known metrics only (others are ignored, for forward
    compatibility), finite, non-negative, capped. Raises InvalidImpact."""
    if raw in (None, {}):
        return {}
    if not isinstance(raw, dict):
        raise InvalidImpact("impact must be an object")
    impact: dict[str, float] = {}
    for metric, value in raw.items():
        if metric not in IMPACT_METRICS:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise InvalidImpact(f"impact.{metric} must be a number")
        if value < 0:
            raise InvalidImpact(f"impact.{metric} can't be negative")
        if value > 0:
            impact[metric] = round(min(float(value), MAX_IMPACT_PER_EVENT), 3)
    return impact


async def count_activity(
    session: AsyncSession, *, day: dt.date, activity_id: UUID, user_id: UUID, impact: dict[str, float]
) -> None:
    """Add one log to the day's counters (call once per new event, in its transaction)."""
    insert = pg_insert(ActivityDailyTotal).values(
        day=day, activity_id=activity_id, logs=1, **{m: impact.get(m, 0) for m in IMPACT_METRICS}
    )
    new = insert.excluded
    await session.execute(
        insert.on_conflict_do_update(
            index_elements=[ActivityDailyTotal.day, ActivityDailyTotal.activity_id],
            set_={
                "logs": ActivityDailyTotal.logs + 1,
                **{m: getattr(ActivityDailyTotal, m) + getattr(new, m) for m in IMPACT_METRICS},
            },
        )
    )
    await session.execute(
        pg_insert(ActivityDailyPerson)
        .values(day=day, activity_id=activity_id, user_id=user_id)
        .on_conflict_do_nothing()
    )


def period_start(period: Period, today: dt.date | None = None) -> dt.date | None:
    today = today or utcnow().date()
    if period is Period.TODAY:
        return today
    if period is Period.WEEK:
        return today - dt.timedelta(days=today.weekday())
    if period is Period.MONTH:
        return today.replace(day=1)
    return None


@dataclass
class Together:
    """What a group of people did together over a period."""

    period: Period
    since: dt.date | None
    people: int = 0
    logs: int = 0
    impact: dict[str, float] = field(default_factory=dict)
    activity_id: UUID | None = None
    others: int | None = None  # people minus the viewer, when the viewer is known
    # The logs and impact of everyone but the viewer, when the viewer is known: the same no matter
    # whether the viewer's own latest logs have arrived yet (the gateway adds those itself).
    others_logs: int | None = None
    others_impact: dict[str, float] | None = None
    cheers: int = 0  # cheers given to the people who did it, over the period
    cheered: bool | None = None  # whether the viewer cheered it today, when the viewer is known
    amounts_shown: bool = True  # only everyone's total is ever hidden so far


def _since(column, since: dt.date | None):
    return column >= since if since else True


def _impact(row: Any) -> dict[str, float]:
    return {m: round(float(getattr(row, m)), 3) for m in IMPACT_METRICS if getattr(row, m)}


def _totals_query(since: dt.date | None) -> Select:
    return select(
        func.coalesce(func.sum(ActivityDailyTotal.logs), 0).label("logs"),
        *(func.coalesce(func.sum(getattr(ActivityDailyTotal, m)), 0).label(m) for m in IMPACT_METRICS),
    ).where(_since(ActivityDailyTotal.day, since))


def _cheers_count(since: dt.date | None) -> Select:
    return select(func.count()).select_from(ActivityDailyCheer).where(  # pylint: disable=not-callable
        _since(ActivityDailyCheer.day, since)
    )


def _people_and_totals() -> Any:
    """Who did what on a day, joined to that activity's totals of the day."""
    same = and_(ActivityDailyTotal.day == ActivityDailyPerson.day,
                ActivityDailyTotal.activity_id == ActivityDailyPerson.activity_id)
    return ActivityDailyPerson.__table__.join(ActivityDailyTotal.__table__, same)


async def metric_total(session: AsyncSession, metric: str, first: dt.date, last: dt.date) -> tuple[float, int]:
    """Everyone's impact in one metric over UTC days first..last (both included), and how many
    people contributed to it: a community goal's progress, from the same daily counters as every
    together view. One statement, so the two agree."""
    if metric not in IMPACT_METRICS:
        raise ValueError(metric)
    column = getattr(ActivityDailyTotal, metric)
    in_scope = ActivityDailyTotal.day.between(first, last)
    total = select(func.coalesce(func.sum(column), 0)).where(in_scope).scalar_subquery()
    people = (
        select(func.count(func.distinct(ActivityDailyPerson.user_id)))
        .select_from(_people_and_totals()).where(in_scope, column > 0).scalar_subquery()
    )
    row = (await session.execute(select(total, people))).one()
    return round(float(row[0]), 3), int(row[1])


async def first_days_at(
    session: AsyncSession, thresholds: Mapping[str, Sequence[int]]
) -> dict[str, tuple[float, dict[int, dt.date]]]:
    """Per metric, everyone's total so far, and for each threshold it has reached the first UTC day
    it was at or above it. All from one statement, so they agree."""
    daily = (
        select(ActivityDailyTotal.day, *(func.sum(getattr(ActivityDailyTotal, m)).label(m) for m in thresholds))
        .group_by(ActivityDailyTotal.day)
        .subquery()
    )
    running = select(daily.c.day, *(func.sum(daily.c[m]).over(order_by=daily.c.day).label(m) for m in thresholds)).subquery()
    asked = [(metric, threshold) for metric, values in thresholds.items() for threshold in values]
    row = (
        await session.execute(
            select(
                *(func.coalesce(func.max(running.c[m]), 0) for m in thresholds),
                *(func.min(running.c.day).filter(running.c[m] >= threshold) for m, threshold in asked),
            )
        )
    ).one()
    found = {metric: (round(float(row[i]), 3), {}) for i, metric in enumerate(thresholds)}
    for (metric, threshold), day in zip(asked, row[len(thresholds):], strict=True):
        if day is not None:
            found[metric][1][threshold] = day
    return found


async def first_days_with(session: AsyncSession, user_id: UUID) -> dict[str, dt.date | None]:
    """Per metric, the UTC day of the person's first log that had any of it, by the same time as
    the daily totals."""
    firsts = [func.min(ScoreEvent.occurred_at).filter(ScoreEvent.impact[m].as_float() > 0) for m in IMPACT_METRICS]
    row = (await session.execute(select(*firsts).where(ScoreEvent.user_id == user_id))).one()
    return {m: at.astimezone(dt.UTC).date() if at else None for m, at in zip(IMPACT_METRICS, row, strict=True)}


def _each_person(since: dt.date | None, *per: Any) -> Select:
    """One row per person (and ``per``), with whether they contributed to each metric: they did an
    activity on a day it had some of it. The daily counters don't know whose it was, so somebody
    whose own log had none counts too (ADR 0016)."""
    return (
        select(*per, ActivityDailyPerson.user_id,
               *(func.bool_or(getattr(ActivityDailyTotal, m) > 0).label(m) for m in IMPACT_METRICS))
        .select_from(_people_and_totals())
        .where(_since(ActivityDailyPerson.day, since), _since(ActivityDailyTotal.day, since))
        .group_by(*per, ActivityDailyPerson.user_id)
    )


def _people_counts(each: Any) -> list[Any]:
    count = func.count()  # pylint: disable=not-callable
    return [count.label("people"), *(count.filter(each.c[m]).label(f"{m}_people") for m in IMPACT_METRICS)]


async def together(session: AsyncSession, period: Period) -> Together:
    """Everyone, every activity. One statement, so the amounts and the people behind them agree."""
    since = period_start(period)
    totals = _totals_query(since).subquery()
    each = _each_person(since).subquery()
    counts = select(*_people_counts(each)).subquery()
    row = (
        await session.execute(
            select(totals, counts, _cheers_count(since).scalar_subquery().label("cheers"))
            .select_from(totals.join(counts, true()))
        )
    ).one()
    floor, people = min_people(), int(row.people)
    if people < floor:
        return Together(period, since, people, people, cheers=int(row.cheers), amounts_shown=False)
    impact = {m: value for m, value in _impact(row).items() if getattr(row, f"{m}_people") >= floor}
    return Together(period, since, people, int(row.logs), impact, cheers=int(row.cheers), amounts_shown=True)


async def together_for_activity(
    session: AsyncSession, activity_id: UUID, period: Period, viewer: UUID | None = None
) -> Together:
    """Everyone who did one activity; `others` leaves the viewer out ("you and 213 others")."""
    since = period_start(period)
    totals = (
        await session.execute(_totals_query(since).where(ActivityDailyTotal.activity_id == activity_id))
    ).one()
    in_scope = and_(ActivityDailyPerson.activity_id == activity_id, _since(ActivityDailyPerson.day, since))
    people = int(
        await session.scalar(select(func.count(func.distinct(ActivityDailyPerson.user_id))).where(in_scope))
        or 0
    )
    others = None
    cheered = None
    others_logs: int | None = None
    others_impact: dict[str, float] | None = None
    if viewer is not None:
        others = int(
            await session.scalar(
                select(func.count(func.distinct(ActivityDailyPerson.user_id))).where(
                    in_scope, ActivityDailyPerson.user_id != viewer
                )
            )
            or 0
        )
        cheered = await _has_cheered(session, activity_id, viewer, utcnow().date())
        others_logs, others_impact = await _others_totals(session, activity_id, since, viewer)
    cheers = int(
        await session.scalar(_cheers_count(since).where(ActivityDailyCheer.activity_id == activity_id)) or 0
    )
    return Together(
        period, since, people, int(totals.logs), _impact(totals), activity_id, others,
        others_logs, others_impact, cheers, cheered,
    )


async def _others_totals(
    session: AsyncSession, activity_id: UUID, since: dt.date | None, viewer: UUID
) -> tuple[int, dict[str, float]]:
    """Everyone's logs and impact for the activity minus the viewer's own events, in one
    statement (one snapshot): counters and events are written in the same transaction, so the
    difference is exact whichever of the viewer's events have been received."""
    totals = _totals_query(since).where(ActivityDailyTotal.activity_id == activity_id).subquery()
    mine_filter = and_(
        ScoreEvent.user_id == viewer,
        ScoreEvent.activity_id == activity_id,
        ScoreEvent.occurred_at >= dt.datetime.combine(since, dt.time(), dt.UTC) if since else True,
    )
    mine = select(
        func.count().label("logs"),  # pylint: disable=not-callable
        *(func.coalesce(func.sum(ScoreEvent.impact[m].as_float()), 0).label(m) for m in IMPACT_METRICS),
    ).where(mine_filter).subquery()
    row = (
        await session.execute(
            select(
                (totals.c.logs - mine.c.logs).label("logs"),
                *((getattr(totals.c, m) - getattr(mine.c, m)).label(m) for m in IMPACT_METRICS),
            )
        )
    ).one()
    impact = {m: round(float(getattr(row, m)), 3) for m in IMPACT_METRICS if round(float(getattr(row, m)), 3) > 0}
    return max(int(row.logs), 0), impact


async def _has_cheered(session: AsyncSession, activity_id: UUID, user_id: UUID, day: dt.date) -> bool:
    return (
        await session.get(ActivityDailyCheer, {"day": day, "activity_id": activity_id, "user_id": user_id})
    ) is not None


class NothingToCheer(LookupError):
    """Nobody has logged the activity today, so there's no one to cheer yet."""


async def cheer(session: AsyncSession, activity_id: UUID, user_id: UUID) -> None:
    """Cheer everyone who did the activity today; cheering again the same day changes nothing."""
    today = utcnow().date()
    done_today = await session.get(ActivityDailyTotal, {"day": today, "activity_id": activity_id})
    if done_today is None or not done_today.logs:
        raise NothingToCheer(str(activity_id))
    await session.execute(
        pg_insert(ActivityDailyCheer)
        .values(day=today, activity_id=activity_id, user_id=user_id, created_at=utcnow())
        .on_conflict_do_nothing(constraint="activity_daily_cheers_pkey")
    )


async def uncheer(session: AsyncSession, activity_id: UUID, user_id: UUID) -> None:
    """Take back today's cheer (a mis-tap); a no-op if there wasn't one."""
    cheer_row = await session.get(
        ActivityDailyCheer, {"day": utcnow().date(), "activity_id": activity_id, "user_id": user_id}
    )
    if cheer_row is not None:
        await session.delete(cheer_row)


async def together_by_activity(
    session: AsyncSession, period: Period, limit: int, offset: int, viewer: UUID | None = None
) -> tuple[list[Together], int]:
    """One entry per activity done in the period, most people first. With a viewer, each entry
    also has `others` (people minus the viewer, if they did it in the period) and `cheered`
    (whether the viewer cheered it today), as for one activity."""
    since = period_start(period)
    people = (
        select(
            ActivityDailyPerson.activity_id,
            func.count(func.distinct(ActivityDailyPerson.user_id)).label("people"),
        )
        .where(_since(ActivityDailyPerson.day, since))
        .group_by(ActivityDailyPerson.activity_id)
        .subquery()
    )
    totals = (
        select(
            ActivityDailyTotal.activity_id,
            func.sum(ActivityDailyTotal.logs).label("logs"),
            *(func.sum(getattr(ActivityDailyTotal, m)).label(m) for m in IMPACT_METRICS),
        )
        .where(_since(ActivityDailyTotal.day, since))
        .group_by(ActivityDailyTotal.activity_id)
        .subquery()
    )
    cheers = (
        select(ActivityDailyCheer.activity_id, func.count().label("cheers"))  # pylint: disable=not-callable
        .where(_since(ActivityDailyCheer.day, since))
        .group_by(ActivityDailyCheer.activity_id)
        .subquery()
    )
    total = await session.scalar(select(func.count()).select_from(totals))  # pylint: disable=not-callable
    query = (
        select(totals, people.c.people, func.coalesce(cheers.c.cheers, 0).label("cheers"))
        .join(people, people.c.activity_id == totals.c.activity_id)
        .outerjoin(cheers, cheers.c.activity_id == totals.c.activity_id)
    )
    if viewer is not None:
        mine = (
            select(ActivityDailyPerson.activity_id)
            .where(ActivityDailyPerson.user_id == viewer, _since(ActivityDailyPerson.day, since))
            .distinct()
            .subquery()
        )
        my_cheers = (
            select(ActivityDailyCheer.activity_id)
            .where(ActivityDailyCheer.user_id == viewer, ActivityDailyCheer.day == utcnow().date())
            .subquery()
        )
        query = (
            query.add_columns(
                mine.c.activity_id.is_not(None).label("did_it"),
                my_cheers.c.activity_id.is_not(None).label("cheered"),
            )
            .outerjoin(mine, mine.c.activity_id == totals.c.activity_id)
            .outerjoin(my_cheers, my_cheers.c.activity_id == totals.c.activity_id)
        )
    rows = (
        await session.execute(
            query.order_by(desc(people.c.people), desc(totals.c.logs), totals.c.activity_id)
            .limit(limit)
            .offset(offset)
        )
    ).all()
    items = [
        Together(
            period, since, int(r.people), int(r.logs), _impact(r), r.activity_id,
            others=None if viewer is None else int(r.people) - int(bool(r.did_it)),
            cheers=int(r.cheers),
            cheered=None if viewer is None else bool(r.cheered),
        )
        for r in rows
    ]
    return items, int(total or 0)


MAX_CHEERS_DAYS = 365
DEFAULT_CHEERS_DAYS = 30


@dataclass
class CheersReceived:
    """Cheers one person's logs got over a window of UTC days. Counts only, never who."""

    since: dt.date
    items: list[tuple[dt.date, UUID, int]]  # (day, activity_id, cheers), newest first
    total: int  # (day, activity) pairs with cheers > 0
    cheers: int  # sum over the window
    people: int  # different people who cheered any of them


_RECEIVED = and_(
    ActivityDailyCheer.day == ActivityDailyPerson.day,
    ActivityDailyCheer.activity_id == ActivityDailyPerson.activity_id,
    ActivityDailyCheer.user_id != ActivityDailyPerson.user_id,  # your own cheer isn't one you received
)


async def cheers_received_between(session: AsyncSession, user_id: UUID, first: dt.date, last: dt.date) -> int:
    """How many cheers their logs received on these UTC days, by the rule of ``cheers_received``."""
    cheers = select(func.count()).select_from(ActivityDailyPerson).join(ActivityDailyCheer, _RECEIVED)  # pylint: disable=not-callable
    mine = (ActivityDailyPerson.user_id == user_id, ActivityDailyPerson.day.between(first, last))
    return await session.scalar(cheers.where(*mine)) or 0


async def cheers_received(
    session: AsyncSession, user_id: UUID, days: int, limit: int, offset: int
) -> CheersReceived:
    """Per (UTC day, activity) the person logged: how many *other* people cheered that activity
    that day. A cheer is for everyone who did the activity that day, so it counts for every one
    of them, whenever in the day they logged. Built from the existing counters' rows
    (activity_daily_people = who logged what, activity_daily_cheers), nothing is stored."""
    since = utcnow().date() - dt.timedelta(days=days - 1)
    mine = ActivityDailyPerson
    cheer_row = ActivityDailyCheer
    joined = (
        select(mine.day, mine.activity_id, cheer_row.user_id.label("cheerer"))
        .join(
            cheer_row,
            _RECEIVED,
        )
        .where(mine.user_id == user_id, mine.day >= since)
        .subquery()
    )
    per_item = (
        select(joined.c.day, joined.c.activity_id, func.count().label("cheers"))  # pylint: disable=not-callable
        .group_by(joined.c.day, joined.c.activity_id)
        .subquery()
    )
    summary = (
        await session.execute(
            select(
                select(func.count()).select_from(per_item).scalar_subquery(),  # pylint: disable=not-callable
                select(func.count()).select_from(joined).scalar_subquery(),  # pylint: disable=not-callable
                select(func.count(func.distinct(joined.c.cheerer))).scalar_subquery(),
            )
        )
    ).one()
    rows = (
        await session.execute(
            select(per_item)
            .order_by(desc(per_item.c.day), desc(per_item.c.cheers), per_item.c.activity_id)
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return CheersReceived(
        since=since,
        items=[(r.day, r.activity_id, int(r.cheers)) for r in rows],
        total=int(summary[0] or 0),
        cheers=int(summary[1] or 0),
        people=int(summary[2] or 0),
    )
