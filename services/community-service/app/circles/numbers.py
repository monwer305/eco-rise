"""What one member sees of what the circle did together (ADR 0013, "Small circles and differencing").

Two weeks, as numbers of logs that move once a day, five minutes after the circle's midnight. Everything a person
sees follows from who is in the circle now, when it started counting and when they joined.
"""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Iterable

from sqlalchemy import Row, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.circles.calendar import ONE_DAY, local_day, unsettled_day, week_start
from app.circles.models import Circle, CircleWeekTotal
from app.circles.schemas import CircleDetail, CircleNumbers, CircleWeek, NumbersState
from app.circles.service import my_circles
from app.models import utcnow

ONE_WEEK = dt.timedelta(days=7)


async def get_circle_with_numbers(session: AsyncSession, circle_id: uuid.UUID, user_id: uuid.UUID) -> CircleDetail | None:
    """None when there's no such circle or the person isn't in it. One statement, so the numbers,
    the members and whether it's counting are from the same moment."""
    now = utcnow()  # before reading: should midnight pass in between, the day that ended waits for the next read
    recent = CircleWeekTotal.week_start >= now.date() - 2 * ONE_WEEK - ONE_DAY  # last week, in any time zone
    query = (
        my_circles(user_id)
        .add_columns(CircleWeekTotal.week_start, CircleWeekTotal.added_on, CircleWeekTotal.logs)
        .outerjoin(CircleWeekTotal, and_(CircleWeekTotal.circle_id == Circle.id, recent))
        .where(Circle.id == circle_id)
    )
    rows = (await session.execute(query)).all()
    if not rows:
        return None
    return CircleDetail.model_validate({**rows[0]._mapping, "numbers": _numbers(rows, now)})


def _numbers(rows: list[Row], now: dt.datetime) -> CircleNumbers:
    circle = rows[0]
    if circle.counting_since is None:
        why = {1: NumbersState.TOO_FEW_MEMBERS, 2: NumbersState.PAIR_NOT_AGREED}
        # Three or more always count, unless V14 didn't know their time zone: then there's no date yet.
        return CircleNumbers(state=why.get(circle.member_count, NumbersState.STARTING))
    today = unsettled_day(now, circle.time_zone)
    joined = local_day(circle.joined_at, circle.time_zone)
    first_day = max(local_day(circle.counting_since, circle.time_zone), joined + ONE_DAY)
    if today <= first_day:  # it isn't over yet
        return CircleNumbers(state=NumbersState.STARTING, first_shown_on=first_day + ONE_DAY)
    seen = [row for row in rows if row.added_on is not None and joined < row.added_on < today]
    this_week = week_start(today)
    return CircleNumbers(
        state=NumbersState.SHOWN,
        updated_on=today,
        this_week=_week(this_week, joined, seen),
        last_week=_week(this_week - ONE_WEEK, joined, seen),
    )


def _week(starts_on: dt.date, joined: dt.date, seen: Iterable[Row]) -> CircleWeek | None:
    """None for a week that was over by the day after they joined: only logs that arrived late
    would be in it, which is no number for the week, and says that they were late."""
    ends_on = starts_on + ONE_WEEK - ONE_DAY
    if joined >= ends_on:
        return None
    return CircleWeek(
        starts_on=starts_on,
        ends_on=ends_on,
        # Only ever about the viewer: not when the circle started or paused, nor when others joined.
        counted_from=joined + ONE_DAY if joined >= starts_on else None,
        logs=sum(row.logs for row in seen if row.week_start == starts_on),
    )
