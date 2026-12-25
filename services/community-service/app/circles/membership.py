"""Changes to who is in a circle, and one person's memberships for export and deletion (ADR 0013).

Lock order everywhere: the person (``user_data.lock_user``), then circle rows ``FOR UPDATE`` in
id order. Whatever was read before a circle's lock may be stale: read it again under the lock.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.circles.models import Circle, CircleMember, CircleRole


async def lock_circle(session: AsyncSession, circle_id: uuid.UUID) -> bool:
    """Lock the circle until the transaction ends; False if it's gone (closed while we waited)."""
    query = select(Circle.id).where(Circle.id == circle_id).with_for_update()
    return await session.scalar(query) is not None


async def get_role(session: AsyncSession, circle_id: uuid.UUID, user_id: uuid.UUID) -> str | None:
    """The person's role in the circle; None if they aren't in it."""
    query = select(CircleMember.role).where(CircleMember.circle_id == circle_id, CircleMember.user_id == user_id)
    return await session.scalar(query)


async def lock_and_get_role(session: AsyncSession, circle_id: uuid.UUID, user_id: uuid.UUID) -> str | None:
    """Lock the circle and read the person's role in it; None if they aren't in it or it's gone."""
    if not await lock_circle(session, circle_id):
        return None
    return await get_role(session, circle_id, user_id)


async def end_invite(session: AsyncSession, circle_id: uuid.UUID) -> None:
    await session.execute(
        update(Circle).where(Circle.id == circle_id).values(invite_hash=None, invite_expires_at=None)
    )


async def member_count_changed(session: AsyncSession, circle_id: uuid.UUID) -> None:
    """Everything that follows from a circle gaining or losing a member (its lock held): an
    agreement to show a pair's numbers was given for the people there at the time, so it ends."""
    # Not yet: starting or stopping counting_since comes with the counting PR (and a backfill).
    await session.execute(update(CircleMember).where(CircleMember.circle_id == circle_id).values(show_pair_totals=False))


async def _pass_on_ownership(session: AsyncSession, circle_id: uuid.UUID) -> bool:
    """Make the longest-standing member owner and drop the old owner's invite; False if nobody
    is left. The old owner's row must be gone already: one owner per circle, per statement."""
    longest_standing = (
        select(CircleMember.id)
        .where(CircleMember.circle_id == circle_id)
        .order_by(CircleMember.joined_at, CircleMember.id)
        .limit(1)
    )
    successor = await session.scalar(longest_standing)
    if successor is None:
        return False
    await session.execute(update(CircleMember).where(CircleMember.id == successor).values(role=CircleRole.OWNER.value))
    await end_invite(session, circle_id)
    return True


async def remove_person(session: AsyncSession, user_id: uuid.UUID) -> int:
    """Account deletion: take the person out of all their circles, passing on the ones they own
    and closing the ones left empty. Returns how many they were in. The caller holds the
    person's lock and has written the tombstone, so they can't join another meanwhile."""
    circle_ids = (
        await session.scalars(
            select(CircleMember.circle_id).where(CircleMember.user_id == user_id).order_by(CircleMember.circle_id)
        )
    ).all()
    removed = 0
    for circle_id in circle_ids:
        if not await lock_circle(session, circle_id):
            continue
        # The role as it is now: the owner may have left while we waited, making this person owner.
        role = await session.scalar(
            delete(CircleMember)
            .where(CircleMember.circle_id == circle_id, CircleMember.user_id == user_id)
            .returning(CircleMember.role)
        )
        if role is None:
            continue
        removed += 1
        if role == CircleRole.OWNER and not await _pass_on_ownership(session, circle_id):
            await session.execute(delete(Circle).where(Circle.id == circle_id))
            continue
        await member_count_changed(session, circle_id)
    return removed


async def export_person(session: AsyncSession, user_id: uuid.UUID) -> list[dict[str, Any]]:
    """The person's circles for their data export: their own membership, nothing about others."""
    rows = await session.execute(
        select(
            Circle.name,
            CircleMember.role,
            CircleMember.joined_at,
            CircleMember.consent_version,
            CircleMember.consented_at,
        )
        .join(CircleMember, CircleMember.circle_id == Circle.id)
        .where(CircleMember.user_id == user_id)
        .order_by(CircleMember.joined_at, CircleMember.id)
    )
    return [dict(row) for row in rows.mappings()]
