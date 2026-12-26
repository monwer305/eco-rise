from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.viewer import viewer_id
from app.core.security import get_token_payload
from app.db import get_session
from app.story.schemas import Story
from app.story.service import weekly_story

router = APIRouter(tags=["story"])


@router.get("/me/story", response_model=Story)
async def my_story(
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> Story:
    """The last full week: what everyone did together, and the caller's part in it."""
    return await weekly_story(session, viewer_id(payload))
