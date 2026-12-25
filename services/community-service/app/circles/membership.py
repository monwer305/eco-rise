"""Changes to who is in a circle, and one person's memberships for export and deletion (ADR 0013).

Lock order everywhere: the person (``user_data.lock_user``), then circle rows ``FOR UPDATE`` in
id order. Whatever was read before a circle's lock may be stale: read it again under the lock.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import delete, or_, select, union, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.circles import counting
from app.circles.models import Circle, CircleMember, CircleRemoval, CircleReport, CircleRole, UserBlock


class NotAMember(Exception):
    """The person isn't in the circle, or there's no such circle."""


class NotAPair(Exception):
    """Only two people agree to show their numbers: more don't need to, one has nobody to ask."""


class PairChanged(Exception):
    """The person agreed with someone who isn't the only other member (any more)."""


class SuccessorRequired(Exception):
    """An owner can't leave the others without an owner."""


class NoSuchSuccessor(Exception):
    """The named successor isn't another member of this circle."""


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
    agreement to show a pair's numbers was given for the people there at the time, so it ends;
    then counting starts or stops."""
    await session.execute(update(CircleMember).where(CircleMember.circle_id == circle_id).values(show_pair_totals=False))
    await counting.start_or_stop(session, circle_id)


async def show_pair_totals(
    session: AsyncSession, circle_id: uuid.UUID, user_id: uuid.UUID, show: bool, other_member_id: uuid.UUID | None = None
) -> None:
    """The person agrees that the two of them see the circle's numbers, or withdraws.
    ``other_member_id``: whom they agree with; it never stands in the way of withdrawing. The
    caller holds their lock."""
    if await get_role(session, circle_id, user_id) is None:
        raise NotAMember  # without waiting for, or holding up, the circle
    if await lock_and_get_role(session, circle_id, user_id) is None:
        raise NotAMember
    not_them = CircleMember.circle_id == circle_id, CircleMember.user_id != user_id
    others = (await session.scalars(select(CircleMember.id).where(*not_them))).all()
    if show and other_member_id is not None and others != [other_member_id]:
        raise PairChanged  # someone else's logs, and theirs to someone else: not what they agreed to
    if len(others) != 1:
        raise NotAPair
    mine = update(CircleMember).where(CircleMember.circle_id == circle_id, CircleMember.user_id == user_id)
    await session.execute(mine.values(show_pair_totals=show))
    await counting.start_or_stop(session, circle_id)


async def _make_owner(session: AsyncSession, circle_id: uuid.UUID, member_id: uuid.UUID) -> None:
    """The invite was the old owner's, so it ends, and so were the names in the removals list. Their
    row must be gone already: one owner per circle, checked per statement."""
    await session.execute(update(CircleMember).where(CircleMember.id == member_id).values(role=CircleRole.OWNER.value))
    await end_invite(session, circle_id)
    await session.execute(update(CircleRemoval).where(CircleRemoval.circle_id == circle_id).values(name_then=None))


async def _pass_on_ownership(session: AsyncSession, circle_id: uuid.UUID) -> bool:
    """Make the longest-standing member owner; False if nobody is left."""
    longest_standing = (
        select(CircleMember.id)
        .where(CircleMember.circle_id == circle_id)
        .order_by(CircleMember.joined_at, CircleMember.id)
        .limit(1)
    )
    successor = await session.scalar(longest_standing)
    if successor is None:
        return False
    await _make_owner(session, circle_id, successor)
    return True


async def leave(session: AsyncSession, circle_id: uuid.UUID, user_id: uuid.UUID, successor_id: uuid.UUID | None) -> None:
    """Take the person out. An owner hands the circle to ``successor_id`` (a member reference), or
    closes it when they're alone. The caller holds the person's lock."""
    if await get_role(session, circle_id, user_id) is None:
        raise NotAMember  # without waiting for, or holding up, the circle
    role = await lock_and_get_role(session, circle_id, user_id)
    if role is None:
        raise NotAMember
    if role == CircleRole.OWNER:
        others = (
            await session.scalars(
                select(CircleMember.id).where(CircleMember.circle_id == circle_id, CircleMember.user_id != user_id)
            )
        ).all()
        # First, so that an owner whose successor just left finds out, instead of closing the circle.
        if successor_id is not None and successor_id not in others:
            raise NoSuchSuccessor
        if not others:
            await session.execute(delete(Circle).where(Circle.id == circle_id))
            return
        if successor_id is None:
            raise SuccessorRequired
    await session.execute(
        delete(CircleMember).where(CircleMember.circle_id == circle_id, CircleMember.user_id == user_id)
    )
    if role == CircleRole.OWNER:
        await _make_owner(session, circle_id, successor_id)
    await member_count_changed(session, circle_id)


async def remove_person(session: AsyncSession, user_id: uuid.UUID) -> int:
    """Account deletion: take the person out of all their circles, passing on the ones they own
    and closing the ones left empty, and clear removals of them and blocks by or of them, and
    their id on reports. Returns
    how many circles they were in. The caller holds the person's lock and has written the
    tombstone, so they can't join another meanwhile."""
    # Circles they were removed from too: their removals change under those locks, taken in order.
    circle_ids = (
        await session.scalars(
            union(
                select(CircleMember.circle_id).where(CircleMember.user_id == user_id),
                select(CircleRemoval.circle_id).where(CircleRemoval.user_id == user_id),
            ).order_by("circle_id")
        )
    ).all()
    removed = 0
    for circle_id in circle_ids:
        if not await lock_circle(session, circle_id):
            continue
        # Under the lock, so including a removal its owner was writing while we waited.
        await session.execute(
            delete(CircleRemoval).where(CircleRemoval.circle_id == circle_id, CircleRemoval.user_id == user_id)
        )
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
    # Last: a block is written under the lock of a circle both are in, and they're in none now.
    # In id order, as the other person may be deleting their account too.
    blocks = select(UserBlock.id).where(or_(UserBlock.blocker_user_id == user_id, UserBlock.blocked_user_id == user_id))
    locked = (await session.scalars(blocks.order_by(UserBlock.id).with_for_update())).all()
    await session.execute(delete(UserBlock).where(UserBlock.id.in_(locked)))
    # Reports by or about them stay, without their id. Written, locked and ordered like blocks.
    by_them, about_them = CircleReport.reporter_user_id == user_id, CircleReport.reported_user_id == user_id
    reports = select(CircleReport.id).where(or_(by_them, about_them)).order_by(CircleReport.id)
    await session.execute(reports.with_for_update())
    await session.execute(update(CircleReport).where(by_them).values(reporter_user_id=None))
    await session.execute(update(CircleReport).where(about_them).values(reported_user_id=None))
    return removed


async def export_person(session: AsyncSession, user_id: uuid.UUID) -> dict[str, list[dict[str, Any]]]:
    """The circles part of the person's data export: their own memberships, when they blocked
    someone and where they were removed. Nothing about others, nor that someone blocked
    or reported them."""
    circles = await session.execute(
        select(
            Circle.name,
            CircleMember.role,
            CircleMember.joined_at,
            CircleMember.consent_version,
            CircleMember.consented_at,
            CircleMember.show_pair_totals,
            CircleMember.idempotency_key,
        )
        .join(CircleMember, CircleMember.circle_id == Circle.id)
        .where(CircleMember.user_id == user_id)
        .order_by(CircleMember.joined_at, CircleMember.id)
    )
    removals = await session.execute(
        # Not name_then: missing, it would tell them that the owner had blocked them.
        select(CircleRemoval.circle_name, CircleRemoval.removed_at)
        .where(CircleRemoval.user_id == user_id)
        .order_by(CircleRemoval.removed_at, CircleRemoval.id)
    )
    blocks = await session.execute(
        select(UserBlock.created_at).where(UserBlock.blocker_user_id == user_id).order_by(UserBlock.created_at)
    )
    reports = await session.execute(
        select(CircleReport.circle_name, CircleReport.reason, CircleReport.created_at)
        .where(CircleReport.reporter_user_id == user_id)  # so an open one: handling clears it
        .order_by(CircleReport.created_at, CircleReport.id)
    )
    parts = {"circles": circles, "circle_removals": removals, "circle_blocks": blocks, "circle_reports": reports}
    return {key: [dict(row) for row in rows.mappings()] for key, rows in parts.items()}
