"""Public "together" counters: what everyone did, and what it adds up to (docs/product.md)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.pagination import Page, PageParams

from app.core.security import GENERIC_AUTH_ERROR, get_optional_token_payload
from app.db import get_session
from app.schemas import ActivityTogetherOut, TogetherOut
from app.services.community import (
    Period,
    together,
    together_by_activity,
    together_for_activity,
)

router = APIRouter(tags=["community"])

PERIOD = Query(
    Period.TODAY, description="today, week (since Monday), month, or all (UTC days)"
)


def _as_out(item, model):
    return model(
        period=item.period,
        since=item.since,
        people=item.people,
        logs=item.logs,
        impact=item.impact,
        **(
            {"activity_id": item.activity_id, "others": item.others}
            if model is ActivityTogetherOut
            else {}
        ),
    )


@router.get("/impact", response_model=TogetherOut)
async def community_impact(
    period: Period = PERIOD, session: AsyncSession = Depends(get_session)
) -> TogetherOut:
    """Everyone together: people, logs and impact over the period."""
    return _as_out(await together(session, period), TogetherOut)


@router.get("/activities", response_model=Page[ActivityTogetherOut])
async def community_activities(
    period: Period = PERIOD,
    page: PageParams = Depends(),
    session: AsyncSession = Depends(get_session),
) -> Page[ActivityTogetherOut]:
    """Per activity done in the period, most people first."""
    items, total = await together_by_activity(session, period, page.limit, page.offset)
    return Page.of([_as_out(i, ActivityTogetherOut) for i in items], total, page)


@router.get("/activities/{activity_id}", response_model=ActivityTogetherOut)
async def community_activity(
    activity_id: uuid.UUID,
    period: Period = PERIOD,
    payload: dict | None = Depends(get_optional_token_payload),
    session: AsyncSession = Depends(get_session),
) -> ActivityTogetherOut:
    """One activity. With a token, `others` counts everyone but the caller: "you and 213 others"."""
    viewer = None
    if payload is not None:
        try:
            viewer = uuid.UUID(str(payload.get("sub")))
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR
            ) from exc
    item = await together_for_activity(session, activity_id, period, viewer)
    return _as_out(item, ActivityTogetherOut)
