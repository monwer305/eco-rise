"""Reports about a circle or one of its members (ADR 0013). Who reported whom is never logged."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.circles.models import Circle, CircleReport, ReportReason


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
