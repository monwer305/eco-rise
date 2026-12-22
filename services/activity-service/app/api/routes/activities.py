"""Public activity catalogue endpoints."""

from __future__ import annotations

from typing import Sequence
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.pagination import Page, PageParams

from app.api.deps import get_session
from app.logging_config import get_logger
from app.models.activity import Activity
from app.schemas.activity import ActivityOut

router = APIRouter(tags=["activities"])
log = get_logger(__name__)


@router.get("/", response_model=Page[ActivityOut])
async def list_activities(
    page: PageParams = Depends(), session: AsyncSession = Depends(get_session)
) -> Page[ActivityOut]:
    active = Activity.is_active.is_(True)
    total = await session.scalar(select(func.count()).select_from(Activity).where(active))  # pylint: disable=not-callable
    result = await session.execute(
        select(Activity)
        .where(active)
        .order_by(Activity.title, Activity.id)  # stable order, so pages don't overlap
        .limit(page.limit)
        .offset(page.offset)
    )
    activities: Sequence[Activity] = result.scalars().all()
    log.debug("Activities retrieved", extra={"count": len(activities)})
    return Page.of(
        [ActivityOut.model_validate(activity, from_attributes=True) for activity in activities],
        total or 0,
        page,
    )


@router.get("/{activity_id}", response_model=ActivityOut)
async def get_activity(activity_id: UUID, session: AsyncSession = Depends(get_session)) -> ActivityOut:
    activity = await session.get(Activity, activity_id)
    if not activity or not activity.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity not found")
    log.debug("Activity fetched", extra={"activity_id": str(activity_id)})
    return ActivityOut.model_validate(activity, from_attributes=True)
