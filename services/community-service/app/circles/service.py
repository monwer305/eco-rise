"""Creating and reading circles (ADR 0013). Changes to who is in one: ``membership.py``."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import Row, Select, case, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.circles.models import Circle, CircleMember, CircleRole
from app.models import utcnow

# The consent text people agree to when they create or join. What members can see of each other
# never widens without a new version, and new consent.
CONSENT_VERSION = 1
MAX_OWNED = 3  # checked when creating, not when a circle is handed over
MAX_CIRCLES = 10  # memberships in total, owned ones included


class TooManyOwned(Exception):
    """The person already owns MAX_OWNED circles."""


class TooManyCircles(Exception):
    """The person is already in MAX_CIRCLES circles."""


class KeyReused(Exception):
    """The person already started a circle with this key, with another name or time zone."""


def my_circles(user_id: uuid.UUID) -> Select:
    """The person's circles, with more than they may see: ``CircleOut`` leaves the rest out."""
    member_count = (
        select(func.count())  # pylint: disable=not-callable
        .select_from(CircleMember).where(CircleMember.circle_id == Circle.id)
        .correlate(Circle).scalar_subquery()
    )
    # A subquery of its own, so it isn't mixed up with the circle_members being counted.
    mine = select(CircleMember).where(CircleMember.user_id == user_id).subquery()
    return (
        select(
            Circle.id, Circle.name, Circle.time_zone, Circle.created_at, Circle.counting_since,
            mine.c.role.label("my_role"), mine.c.id.label("my_member_id"),
            mine.c.joined_at, mine.c.show_pair_totals, member_count.label("member_count"),
            case(
                ((mine.c.role == CircleRole.OWNER.value) & (Circle.invite_expires_at > utcnow()), Circle.invite_expires_at)
            ).label("invite_expires_at"),
        )
        .join(mine, mine.c.circle_id == Circle.id)
        .order_by(mine.c.joined_at, mine.c.id)
    )


async def list_circles(session: AsyncSession, user_id: uuid.UUID, limit: int, offset: int) -> tuple[Sequence[Row], int]:
    """The circles the person is in, the one they joined first first."""
    total = await session.scalar(
        select(func.count())  # pylint: disable=not-callable
        .select_from(CircleMember).where(CircleMember.user_id == user_id)
    )
    rows = (await session.execute(my_circles(user_id).limit(limit).offset(offset))).all()
    return rows, total or 0


async def get_circle(session: AsyncSession, circle_id: uuid.UUID, user_id: uuid.UUID) -> Row | None:
    """None when there's no such circle or the person isn't in it: callers can't tell which."""
    return (await session.execute(my_circles(user_id).where(Circle.id == circle_id))).one_or_none()


async def list_members(session: AsyncSession, circle_id: uuid.UUID, limit: int, offset: int) -> Sequence[Row]:
    """The circle's members, longest-standing first."""
    query = (
        select(CircleMember.id, CircleMember.user_id, CircleMember.role)
        .where(CircleMember.circle_id == circle_id)
        .order_by(CircleMember.joined_at, CircleMember.id)
    )
    return (await session.execute(query.limit(limit).offset(offset))).all()


async def find_started(session: AsyncSession, user_id: uuid.UUID, key: str, *, name: str, time_zone: str) -> Row | None:
    """The circle the person already started with this key, if they are still in it. The caller holds
    the person's lock, so a parallel request with the same key has finished or hasn't begun."""
    with_key = select(CircleMember.circle_id).where(CircleMember.user_id == user_id, CircleMember.idempotency_key == key)
    circle_id = await session.scalar(with_key)
    started = await get_circle(session, circle_id, user_id) if circle_id else None
    if started is not None and (started.name, started.time_zone) != (name, time_zone):
        raise KeyReused
    return started


async def create_circle(
    session: AsyncSession, user_id: uuid.UUID, *, name: str, time_zone: str, key: str | None = None
) -> uuid.UUID:
    """A new circle owned by the person, whose lock the caller holds: it makes the limits exact."""
    roles = (await session.scalars(select(CircleMember.role).where(CircleMember.user_id == user_id))).all()
    if roles.count(CircleRole.OWNER.value) >= MAX_OWNED:
        raise TooManyOwned
    if len(roles) >= MAX_CIRCLES:
        raise TooManyCircles
    now = utcnow()
    circle = Circle(id=uuid.uuid4(), name=name, time_zone=time_zone, created_at=now)
    session.add(circle)
    await session.flush()  # the circle first: the models declare no relationship to order them by
    session.add(
        CircleMember(
            circle_id=circle.id, user_id=user_id, role=CircleRole.OWNER.value,
            joined_at=now, consent_version=CONSENT_VERSION, consented_at=now, idempotency_key=key,
        )
    )
    await session.flush()
    return circle.id


async def rename_circle(session: AsyncSession, circle_id: uuid.UUID, name: str) -> None:
    """The caller holds the circle's lock, as its owner."""
    await session.execute(update(Circle).where(Circle.id == circle_id).values(name=name))


async def close_circle(session: AsyncSession, circle_id: uuid.UUID) -> None:
    """Delete it, members and all. The caller holds the circle's lock, as its owner."""
    await session.execute(delete(Circle).where(Circle.id == circle_id))
