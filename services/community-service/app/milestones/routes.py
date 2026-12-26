from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.viewer import viewer_id
from app.core.security import get_token_payload
from app.db import get_session
from app.milestones.schemas import SharedMilestones
from app.milestones.service import shared_milestones

router = APIRouter(tags=["milestones"])


@router.get("/me/milestones", response_model=SharedMilestones)
async def my_shared_milestones(
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> SharedMilestones:
    """What everyone reached together, whether the caller was part of it, and what comes next."""
    return await shared_milestones(session, viewer_id(payload))
