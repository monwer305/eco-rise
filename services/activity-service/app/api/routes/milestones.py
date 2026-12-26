"""What the caller's logs have reached (``/activities/my/milestones``; the gateway's /v1/me/milestones)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.api.routes.submissions import _parse_user_uuid
from app.core.security import AuthenticatedUser, get_current_user
from app.schemas.milestone import MyMilestones
from app.services.milestones import my_milestones

router = APIRouter(prefix="/my/milestones", tags=["milestones"])


@router.get("", response_model=MyMilestones)
async def get_my_milestones(
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MyMilestones:
    """The weeks the caller took part in, and what they reached and when: only their own (ADR 0014)."""
    return await my_milestones(session, _parse_user_uuid(current_user))
