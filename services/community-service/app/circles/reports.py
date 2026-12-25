"""Reports about a circle or one of its members (ADR 0013). Who reported whom is never logged."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.circles.models import Circle, CircleReport, ReportReason
from app.models import utcnow


MAX_OPEN = 20  # per reporter, so nobody floods the operators by making circles and reporting them


class TooManyOpenReports(Exception):
    """The person has MAX_OPEN reports nobody has handled yet."""


async def report(
    session: AsyncSession,
    circle_id: uuid.UUID,
    reporter: uuid.UUID,
    reason: ReportReason,
    member: tuple[uuid.UUID, uuid.UUID] | None,
) -> None:
    """Report the circle, or ``member`` (reference, user id). While the reporter has one open about
    the same target, another is a no-op. The caller holds the person's lock and the circle's, and
    found the member under it: an account deletion takes both, then clears its ids here."""
    member_id, reported = member or (circle_id, None)
    # Handling a report clears its reporter, so these are the open ones; exact under the person's lock.
    mine = (await session.scalars(select(CircleReport.target_ref).where(CircleReport.reporter_user_id == reporter))).all()
    if member_id in mine:
        return
    if len(mine) >= MAX_OPEN:
        raise TooManyOpenReports
    row = CircleReport(
        circle_id=circle_id,
        circle_name=await session.scalar(select(Circle.name).where(Circle.id == circle_id)),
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
