"""Creating and cancelling a circle's shared challenge (ADR 0013). The caller holds the circle's
lock, as its owner. Nothing here says who that was."""

from __future__ import annotations

import uuid

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.circles.calendar import ONE_DAY, local_day, start_of_day
from app.circles.models import Circle, CircleChallenge
from app.circles.schemas import ChallengeOut
from app.models import utcnow


class ChallengeRunning(Exception):
    """The circle has one that isn't over: running, or still to start."""


async def create(
    session: AsyncSession, circle_id: uuid.UUID, *, activity_id: uuid.UUID, title: str, target: int, days: int
) -> ChallengeOut:
    """One for ``days`` whole days from the circle's next midnight. Late logs may still be counted in
    the one before: that one is over, so it isn't in the way."""
    now = utcnow()  # under the lock: midnight may have passed while we waited
    unfinished = select(CircleChallenge.id).where(
        CircleChallenge.circle_id == circle_id, CircleChallenge.cancelled_at.is_(None), CircleChallenge.ends_at > now
    )
    if await session.scalar(unfinished.limit(1)) is not None:
        raise ChallengeRunning
    time_zone = await session.scalar(select(Circle.time_zone).where(Circle.id == circle_id))
    first = local_day(now, time_zone) + ONE_DAY
    after = first + days * ONE_DAY
    challenge = CircleChallenge(
        id=uuid.uuid4(), circle_id=circle_id, activity_id=activity_id, activity_title=title, target=target,
        # Each from its own date: days aren't all 24 hours long.
        starts_at=start_of_day(first, time_zone), ends_at=start_of_day(after, time_zone), created_at=now,
    )
    session.add(challenge)
    await session.flush()
    return ChallengeOut(
        id=challenge.id, activity_id=activity_id, activity_title=title, target=target,
        starts_on=first, ends_on=after - ONE_DAY,
    )


async def cancel(session: AsyncSession, circle_id: uuid.UUID, challenge_id: uuid.UUID) -> bool:
    """End it now, for good; False when this circle has no such challenge, or it is over already."""
    now = utcnow()
    query = (
        update(CircleChallenge)
        .where(
            CircleChallenge.id == challenge_id, CircleChallenge.circle_id == circle_id,
            CircleChallenge.cancelled_at.is_(None), CircleChallenge.ends_at > now,
        )
        .values(cancelled_at=now)
        .returning(CircleChallenge.id)
    )
    return await session.scalar(query) is not None
