"""Reports about a circle or one of its members (ADR 0013). Who reported whom is never logged."""

from __future__ import annotations

import uuid

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.circles.models import Circle, CircleReport, ReportReason
from app.models import utcnow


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
    row = pg_insert(CircleReport).values(
        id=uuid.uuid4(),
        circle_id=circle_id,
        circle_name=select(Circle.name).where(Circle.id == circle_id).scalar_subquery(),
        target_ref=member_id,
        reporter_user_id=reporter,
        reported_user_id=reported,
        reason=reason.value,
        created_at=utcnow(),
    )
    await session.execute(
        row.on_conflict_do_nothing(
            index_elements=["reporter_user_id", "target_ref"],
            index_where=text("handled_at IS NULL AND reporter_user_id IS NOT NULL"),
        )
    )
