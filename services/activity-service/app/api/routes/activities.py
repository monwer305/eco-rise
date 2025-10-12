"""Public activity catalogue endpoints."""

from __future__ import annotations

from typing import Sequence
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.logging_config import get_logger
from app.models.activity import Activity
from app.schemas.activity import ActivityOut

router = APIRouter(tags=["activities"])
log = get_logger(__name__)


@router.get("/", response_model=list[ActivityOut])
async def list_activities(session: AsyncSession = Depends(get_session)) -> list[ActivityOut]:
    result = await session.execute(select(Activity).where(Activity.is_active.is_(True)))
    activities: Sequence[Activity] = result.scalars().all()
    log.debug("Activities retrieved", extra={"count": len(activities)})
    return [ActivityOut.model_validate(activity, from_attributes=True) for activity in activities]


@router.get("/{activity_id}", response_model=ActivityOut)
async def get_activity(activity_id: UUID, session: AsyncSession = Depends(get_session)) -> ActivityOut:
    activity = await session.get(Activity, activity_id)
    if not activity or not activity.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity not found")
    log.debug("Activity fetched", extra={"activity_id": str(activity_id)})
    return ActivityOut.model_validate(activity, from_attributes=True)
