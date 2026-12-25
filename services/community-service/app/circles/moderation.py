"""Removing someone from a circle, and blocking someone (ADR 0013).

Both are written under a circle's lock while the target is still a member there. An account
deletion takes the same lock and clears removals and blocks after it (``membership.remove_person``),
so it sees every such row; once it is done the membership is gone and there is nobody to name.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Sequence
from typing import Any

from fastapi import HTTPException
from sqlalchemy import Row, and_, case, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.errors import api_error

from app.circles.membership import member_count_changed
from app.circles.models import Circle, CircleMember, CircleRemoval, UserBlock
from app.models import utcnow


async def find_member(session: AsyncSession, circle_id: uuid.UUID, member_id: uuid.UUID) -> uuid.UUID | None:
    """Whose membership this is, if it is one of this circle."""
    query = select(CircleMember.user_id).where(CircleMember.id == member_id, CircleMember.circle_id == circle_id)
    return await session.scalar(query)


def no_such_member() -> HTTPException:
    return api_error(404, "member_not_found", "That person isn't in this circle any more")


async def target_member(session: AsyncSession, circle_id: uuid.UUID, viewer: uuid.UUID, member_id: uuid.UUID) -> uuid.UUID:
    """The other member something is about, or the error that says why not."""
    person = await find_member(session, circle_id, member_id)
    if person is None:
        raise no_such_member()
    if person == viewer:
        raise api_error(409, "not_yourself", "You can't do this to yourself")
    return person


async def hidden_from(session: AsyncSession, viewer: uuid.UUID, people: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """Those of ``people`` whose name the viewer doesn't see: a block between them, either way."""
    mine, theirs = UserBlock.blocker_user_id == viewer, UserBlock.blocked_user_id == viewer
    query = select(case((mine, UserBlock.blocked_user_id), else_=UserBlock.blocker_user_id)).where(
        or_(and_(mine, UserBlock.blocked_user_id.in_(people)), and_(theirs, UserBlock.blocker_user_id.in_(people)))
    )
    return set((await session.scalars(query)).all())


async def remove_member(session: AsyncSession, circle_id: uuid.UUID, user_id: uuid.UUID, name: str | None) -> None:
    """The caller holds the circle's lock, as its owner, and found the member under it."""
    await session.execute(
        delete(CircleMember).where(CircleMember.circle_id == circle_id, CircleMember.user_id == user_id)
    )
    circle_name = select(Circle.name).where(Circle.id == circle_id).scalar_subquery()
    values = {"circle_name": circle_name, "name_then": name, "removed_at": utcnow(), "lifted_at": None}
    row = pg_insert(CircleRemoval).values(id=uuid.uuid4(), circle_id=circle_id, user_id=user_id, **values)
    await session.execute(row.on_conflict_do_update(index_elements=["circle_id", "user_id"], set_=values))
    await member_count_changed(session, circle_id)


async def block(session: AsyncSession, blocker: uuid.UUID, blocked: uuid.UUID, name: str | None) -> None:
    """Again is a no-op. The caller holds the lock of a circle both are in, read under it."""
    row = pg_insert(UserBlock).values(
        id=uuid.uuid4(), blocker_user_id=blocker, blocked_user_id=blocked, name_then=name, created_at=utcnow()
    )
    await session.execute(row.on_conflict_do_nothing(index_elements=["blocker_user_id", "blocked_user_id"]))


async def _page(session: AsyncSession, model: Any, mine: Any, newest: Any, limit: int, offset: int) -> tuple[Sequence[Row], int]:
    total = await session.scalar(select(func.count()).select_from(model).where(mine))  # pylint: disable=not-callable
    query = select(model.id, model.name_then, newest).where(mine).order_by(newest.desc(), model.id)
    return (await session.execute(query.limit(limit).offset(offset))).all(), total or 0


async def list_removals(session: AsyncSession, circle_id: uuid.UUID, limit: int, offset: int) -> tuple[Sequence[Row], int]:
    mine = and_(CircleRemoval.circle_id == circle_id, CircleRemoval.lifted_at.is_(None))
    return await _page(session, CircleRemoval, mine, CircleRemoval.removed_at, limit, offset)


async def list_blocks(session: AsyncSession, blocker: uuid.UUID, limit: int, offset: int) -> tuple[Sequence[Row], int]:
    return await _page(session, UserBlock, UserBlock.blocker_user_id == blocker, UserBlock.created_at, limit, offset)


async def lift_removal(session: AsyncSession, circle_id: uuid.UUID, removal_id: uuid.UUID) -> bool:
    """Let the person join again; False if this circle has no such removal, or it was lifted before.
    The row stays: it isn't the owner's to end their right to report (``reports.report_as_removed``)."""
    query = update(CircleRemoval).where(
        CircleRemoval.id == removal_id, CircleRemoval.circle_id == circle_id, CircleRemoval.lifted_at.is_(None)
    )
    return (await session.execute(query.values(lifted_at=utcnow(), name_then=None))).rowcount > 0


async def unblock(session: AsyncSession, blocker: uuid.UUID, block_id: uuid.UUID) -> bool:
    """False if the person has no such block."""
    query = delete(UserBlock).where(UserBlock.id == block_id, UserBlock.blocker_user_id == blocker)
    return (await session.execute(query)).rowcount > 0
