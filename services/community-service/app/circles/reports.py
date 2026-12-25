"""Reports about a circle or one of its members (ADR 0013). Who reported whom is never logged."""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Sequence

from sqlalchemy import ColumnElement, Row, and_, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.errors import api_error

from app.circles.membership import get_role, lock_and_get_role
from app.circles.models import Circle, CircleMember, CircleRemoval, CircleReport, ReportReason
from app.circles.moderation import no_such_member, target_member
from app.models import utcnow

MAX_OPEN = 20  # per reporter, so nobody floods the operators by making circles and reporting them


AFTER_REMOVAL = dt.timedelta(days=30)


async def report_as_member(
    session: AsyncSession, circle_id: uuid.UUID, reporter: uuid.UUID, reason: ReportReason, member_id: uuid.UUID | None
) -> bool:
    """Report the circle, or another member of it; False if the reporter isn't in it. The caller
    holds the reporter's lock. This takes the circle's and finds the member under it: an account
    deletion takes both, then clears its ids here."""
    if await get_role(session, circle_id, reporter) is None:  # without waiting for the circle's lock
        return False
    if await lock_and_get_role(session, circle_id, reporter) is None:
        return False
    reported = await target_member(session, circle_id, reporter, member_id) if member_id else None
    name = await session.scalar(select(Circle.name).where(Circle.id == circle_id))
    await _report(session, circle_id, name, reporter, reason, (member_id, reported) if member_id else None)
    return True


def _reportable_by(person: uuid.UUID) -> ColumnElement[bool]:
    """Which removals let the person report the circle as someone outside it: theirs, for
    AFTER_REMOVAL, lifted since or not. The one condition behind both the list and the permission."""
    inside = select(CircleMember.id).where(
        CircleMember.circle_id == CircleRemoval.circle_id, CircleMember.user_id == person
    )
    return and_(
        CircleRemoval.user_id == person, CircleRemoval.removed_at > utcnow() - AFTER_REMOVAL, ~inside.exists()
    )


async def list_reportable(
    session: AsyncSession, person: uuid.UUID, limit: int, offset: int
) -> tuple[Sequence[Row], int]:
    """The circles the person can report from outside, the latest removal first."""
    mine = _reportable_by(person)
    total = await session.scalar(select(func.count()).select_from(CircleRemoval).where(mine))  # pylint: disable=not-callable
    query = select(CircleRemoval.circle_id, CircleRemoval.circle_name, CircleRemoval.removed_at).where(mine)
    query = query.order_by(CircleRemoval.removed_at.desc(), CircleRemoval.id).limit(limit).offset(offset)
    return (await session.execute(query)).all(), total or 0


async def report_as_removed(
    session: AsyncSession, circle_id: uuid.UUID, reporter: uuid.UUID, reason: ReportReason, member_id: uuid.UUID | None
) -> bool:
    """Report the circle for AFTER_REMOVAL after its owner took the reporter out, lifted since or
    not; False if that isn't so. Without the circle's lock, which someone outside shouldn't hold up: the caller holds
    the reporter's, so their deletion comes before or after, and the report doesn't need the circle."""
    removal = select(CircleRemoval.circle_name).where(
        CircleRemoval.circle_id == circle_id, _reportable_by(reporter)
    )
    name = await session.scalar(removal)  # as it was then: they aren't told of a new one
    if name is None:
        return False
    if member_id is not None:
        raise no_such_member()  # never looked up: they'd learn who is still in
    await _report(session, circle_id, name, reporter, reason, None)
    return True


async def _report(
    session: AsyncSession, circle_id: uuid.UUID, circle_name: str, reporter: uuid.UUID, reason: ReportReason,
    member: tuple[uuid.UUID, uuid.UUID] | None,
) -> None:
    """While the reporter has one open about the same target, another is a no-op."""
    member_id, reported = member or (circle_id, None)
    # Handling a report clears its reporter, so these are the open ones; exact under the person's lock.
    mine = (await session.scalars(select(CircleReport.target_ref).where(CircleReport.reporter_user_id == reporter))).all()
    if member_id in mine:
        return
    if len(mine) >= MAX_OPEN:
        raise api_error(409, "too_many_open_reports", "We're still looking at your other reports")
    row = CircleReport(
        circle_id=circle_id,
        circle_name=circle_name,
        target_ref=member_id,
        reporter_user_id=reporter,
        reported_user_id=reported,
        reason=reason.value,
    )
    session.add(row)
    await session.flush()


async def count_open(session: AsyncSession) -> int:
    query = select(func.count()).select_from(CircleReport)  # pylint: disable=not-callable
    return await session.scalar(query.where(CircleReport.handled_at.is_(None))) or 0


async def list_reports(session: AsyncSession, limit: int, offset: int) -> tuple[Sequence[CircleReport], int]:
    """Open ones first, the oldest first; then handled ones, the latest first."""
    total = await session.scalar(select(func.count()).select_from(CircleReport))  # pylint: disable=not-callable
    order = (CircleReport.handled_at.desc().nulls_first(), CircleReport.created_at, CircleReport.id)
    rows = await session.scalars(select(CircleReport).order_by(*order).limit(limit).offset(offset))
    return rows.all(), total or 0


async def mark_handled(session: AsyncSession, report_id: uuid.UUID) -> bool:
    """Close it and forget both people; again changes nothing. False if there's no such report."""
    now_handled = update(CircleReport).where(CircleReport.id == report_id).values(
        handled_at=func.coalesce(CircleReport.handled_at, utcnow()), reporter_user_id=None, reported_user_id=None
    )
    return (await session.execute(now_handled)).rowcount > 0
