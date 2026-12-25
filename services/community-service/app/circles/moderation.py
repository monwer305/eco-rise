"""Removing someone from a circle (ADR 0013).

A removal is written under a circle's lock while the target is still a member there. An account
deletion takes the same lock and clears removals after it (``membership.remove_person``),
so it sees every such row; once it is done the membership is gone and there is nobody to name.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import Row, delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.circles.membership import member_count_changed
from app.circles.models import Circle, CircleMember, CircleRemoval
from app.models import utcnow


async def find_member(session: AsyncSession, circle_id: uuid.UUID, member_id: uuid.UUID) -> uuid.UUID | None:
    """Whose membership this is, if it is one of this circle."""
    query = select(CircleMember.user_id).where(CircleMember.id == member_id, CircleMember.circle_id == circle_id)
    return await session.scalar(query)


async def remove_member(session: AsyncSession, circle_id: uuid.UUID, user_id: uuid.UUID, name: str | None) -> None:
    """The caller holds the circle's lock, as its owner, and found the member under it."""
    await session.execute(
        delete(CircleMember).where(CircleMember.circle_id == circle_id, CircleMember.user_id == user_id)
    )
    circle_name = select(Circle.name).where(Circle.id == circle_id).scalar_subquery()
    values = {"circle_name": circle_name, "name_then": name, "removed_at": utcnow()}
    row = pg_insert(CircleRemoval).values(id=uuid.uuid4(), circle_id=circle_id, user_id=user_id, **values)
    await session.execute(row.on_conflict_do_update(index_elements=["circle_id", "user_id"], set_=values))
    await member_count_changed(session, circle_id)


async def list_removals(session: AsyncSession, circle_id: uuid.UUID, limit: int, offset: int) -> tuple[Sequence[Row], int]:
    mine = CircleRemoval.circle_id == circle_id
    total = await session.scalar(select(func.count()).select_from(CircleRemoval).where(mine))  # pylint: disable=not-callable
    query = (
        select(CircleRemoval.id, CircleRemoval.name_then, CircleRemoval.removed_at)
        .where(mine)
        .order_by(CircleRemoval.removed_at.desc(), CircleRemoval.id)
    )
    return (await session.execute(query.limit(limit).offset(offset))).all(), total or 0


async def lift_removal(session: AsyncSession, circle_id: uuid.UUID, removal_id: uuid.UUID) -> bool:
    """False if this circle has no such removal."""
    query = delete(CircleRemoval).where(CircleRemoval.id == removal_id, CircleRemoval.circle_id == circle_id)
    return (await session.execute(query)).rowcount > 0
