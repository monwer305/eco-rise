"""Reporting a circle or a member, and what operators do with it (ADR 0013)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.errors import api_error
from eco_common.pagination import Page, PageParams

from app.api.viewer import living_viewer, viewer_id
from app.circles import limits, reports, service
from app.circles.membership import get_role, lock_and_get_role, lock_circle
from app.circles.moderation_routes import target_member
from app.circles.routes import not_found
from app.circles.schemas import ReportOut, ReportRequest
from app.core.security import get_token_payload, require_super_admin
from app.db import get_session
from app.logging_config import get_logger

router = APIRouter(tags=["circles"])
admin_router = APIRouter(prefix="/admin/circles", tags=["admin"])
log = get_logger(__name__)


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


@admin_router.get("/reports", response_model=Page[ReportOut])
async def list_reports(
    response: Response,
    page: PageParams = Depends(),
    _: dict = Depends(require_super_admin),
    session: AsyncSession = Depends(get_session),
) -> Page[ReportOut]:
    """Open reports first, the oldest first. The only circles answer with user ids."""
    response.headers["Cache-Control"] = "no-store"
    rows, total = await reports.list_reports(session, page.limit, page.offset)
    return Page.of([ReportOut.model_validate(row) for row in rows], total, page)


@admin_router.post("/reports/{report_id}/handled", status_code=204, response_class=Response)
async def mark_handled(
    report_id: uuid.UUID,
    payload: dict = Depends(require_super_admin),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Dealt with: the report stays, without either person's id. Idempotent."""
    if not await reports.mark_handled(session, report_id):
        raise api_error(404, "report_not_found", "There's no such report")
    await session.commit()
    log.info("Circle report handled", extra={"report_id": str(report_id), "admin_id": str(viewer_id(payload))})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@admin_router.delete("/{circle_id}", status_code=204, response_class=Response)
async def close_circle(
    circle_id: uuid.UUID,
    payload: dict = Depends(require_super_admin),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Close any circle. Reports about it stay."""
    if not await lock_circle(session, circle_id):
        raise not_found()
    await service.close_circle(session, circle_id)
    await session.commit()
    log.info("Circle closed by an admin", extra={"circle_id": str(circle_id), "admin_id": str(viewer_id(payload))})
    return Response(status_code=status.HTTP_204_NO_CONTENT)
