"""Reporting a circle or a member (ADR 0013)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.errors import api_error

from app.api.viewer import living_viewer, viewer_id
from app.circles import limits, reports
from app.circles.membership import get_role, lock_and_get_role
from app.circles.moderation_routes import target_member
from app.circles.routes import not_found
from app.circles.schemas import ReportRequest
from app.core.security import get_token_payload
from app.db import get_session

router = APIRouter(tags=["circles"])


async def _limited_payload(payload: dict = Depends(get_token_payload)) -> dict:
    await limits.reports.check(viewer_id(payload))
    return payload


@router.post("/circles/{circle_id}/reports", status_code=204, response_class=Response)
async def report(
    circle_id: uuid.UUID,
    body: ReportRequest,
    payload: dict = Depends(_limited_payload),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Tell the operators about the circle, or a member of it. Nobody in the circle is told."""
    viewer = await living_viewer(session, payload)
    if await get_role(session, circle_id, viewer) is None:  # without waiting for the circle's lock
        raise not_found()
    if await lock_and_get_role(session, circle_id, viewer) is None:
        raise not_found()
    member = None
    if body.member_id is not None:
        member = (body.member_id, await target_member(session, circle_id, viewer, body.member_id))
    try:
        await reports.report(session, circle_id, viewer, body.reason, member)
    except reports.TooManyOpenReports as exc:
        raise api_error(409, "too_many_open_reports", "We're still looking at your other reports") from exc
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
