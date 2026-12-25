"""When a circle's numbers are counted (ADR 0013, "Small circles and differencing").

While they're hidden, nothing is added to them, ever: a total that had grown out of sight would
tell one member what the others did as soon as it showed.
"""

from __future__ import annotations

import uuid

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.circles.calendar import local_day, next_midnight
from app.circles.models import Circle, CircleMember, CircleWeekTotal
from app.models import utcnow

ENOUGH_MEMBERS = 3  # to count without asking; a pair counts when both agreed


async def start_or_stop(session: AsyncSession, circle_id: uuid.UUID) -> None:
    """Bring ``counting_since`` in line with who is in the circle and what they agreed to. The
    caller holds the circle's lock, so the time read here is later than any log counted before."""
    circle = (
        await session.execute(select(Circle.time_zone, Circle.counting_since).where(Circle.id == circle_id))
    ).one()
    agreed = (await session.scalars(select(CircleMember.show_pair_totals).where(CircleMember.circle_id == circle_id))).all()
    counts = len(agreed) >= ENOUGH_MEMBERS or (len(agreed) == 2 and all(agreed))
    if counts == (circle.counting_since is not None):
        return  # an agreed pair that gains a member keeps its start
    now = utcnow()
    since = next_midnight(now, circle.time_zone) if counts else None
    await session.execute(update(Circle).where(Circle.id == circle_id).values(counting_since=since))
    if not counts:  # today's were never shown, and part of a day would say more than a whole one
        today = local_day(now, circle.time_zone)
        await session.execute(
            delete(CircleWeekTotal).where(CircleWeekTotal.circle_id == circle_id, CircleWeekTotal.added_on >= today)
        )
