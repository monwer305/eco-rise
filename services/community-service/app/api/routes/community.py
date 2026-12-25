"""Public "together" counters: what everyone did, and what it adds up to (docs/product.md)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.pagination import Page, PageParams

from eco_common.errors import api_error

from app.core.security import GENERIC_AUTH_ERROR, get_optional_token_payload, get_token_payload
from app.db import get_session
from app.schemas import (
    ActivityTogetherOut, CheersReceivedOut, CheersReceivedPage, CommunityGoalOut, RecentGroupOut, TogetherOut,
)
from app.services import recent
from app.services.goals import current_goal, goal_out
from app.services.user_data import is_deleted, lock_user
from app.services.community import (
    DEFAULT_CHEERS_DAYS,
    MAX_CHEERS_DAYS,
    NothingToCheer,
    Period,
    cheer,
    cheers_received,
    together,
    together_by_activity,
    together_for_activity,
    uncheer,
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
        cheers=item.cheers,
        **(
            {
                "activity_id": item.activity_id,
                "others": item.others,
                "cheered": item.cheered,
                "others_logs": item.others_logs,
                "others_impact": item.others_impact,
            }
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


@router.get("/goal", response_model=CommunityGoalOut)
async def community_goal(session: AsyncSession = Depends(get_session)) -> CommunityGoalOut:
    """The community goal for today, else one that ended in the last 3 days (to celebrate or
    close it), else `{"goal": null}`. Progress is everyone's impact in the goal's metric."""
    found = await current_goal(session)
    return CommunityGoalOut(goal=None if found is None else goal_out(found))


@router.get("/recent", response_model=Page[RecentGroupOut])
async def community_recent(
    limit: int = Query(recent.DEFAULT_LIMIT, ge=1, le=recent.MAX_LIMIT, description="Groups to return"),
    session: AsyncSession = Depends(get_session),
) -> Page[RecentGroupOut]:
    """Groups who did the same activity lately: `last_hour` (10-70 min ago) first, then `earlier`
    (up to 24 h), by activity_id. Only groups of at least COMMUNITY_RECENT_MIN_PEOPLE different
    people; nothing from the last 10 minutes. `total` = items returned. Cached 60 s."""
    groups = await recent.cached_recent_groups(session, limit)
    items = [RecentGroupOut(activity_id=g.activity_id, people=g.people, window=g.window) for g in groups]
    return Page(items=items, total=len(items), limit=limit, offset=0)


@router.get("/activities", response_model=Page[ActivityTogetherOut])
async def community_activities(
    period: Period = PERIOD,
    page: PageParams = Depends(),
    payload: dict | None = Depends(get_optional_token_payload),
    session: AsyncSession = Depends(get_session),
) -> Page[ActivityTogetherOut]:
    """Per activity done in the period, most people first. With a token, each item's `others`
    leaves the caller out and `cheered` says whether they cheered it today."""
    viewer = _user_id(payload) if payload is not None else None
    items, total = await together_by_activity(session, period, page.limit, page.offset, viewer)
    return Page.of([_as_out(i, ActivityTogetherOut) for i in items], total, page)


@router.get("/activities/{activity_id}", response_model=ActivityTogetherOut)
async def community_activity(
    activity_id: uuid.UUID,
    period: Period = PERIOD,
    payload: dict | None = Depends(get_optional_token_payload),
    session: AsyncSession = Depends(get_session),
) -> ActivityTogetherOut:
    """One activity. With a token, `others` counts everyone but the caller: "you and 213 others"."""
    viewer = _user_id(payload) if payload is not None else None
    item = await together_for_activity(session, activity_id, period, viewer)
    return _as_out(item, ActivityTogetherOut)


def _user_id(payload: dict) -> uuid.UUID:
    try:
        return uuid.UUID(str(payload.get("sub")))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR) from exc


async def _living_viewer(session: AsyncSession, payload: dict) -> uuid.UUID:
    """The caller, unless their account was deleted (ADR 0007): their access token stays valid
    here until it expires, but a deleted person can't add cheers. Generic 401, like a bad token."""
    viewer = _user_id(payload)
    await lock_user(session, viewer)  # a deletion running now finishes first, or waits for us
    if await is_deleted(session, viewer):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR)
    return viewer


@router.post("/activities/{activity_id}/cheers", response_model=ActivityTogetherOut)
async def cheer_activity(
    activity_id: uuid.UUID,
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> ActivityTogetherOut:
    """Cheer everyone who did this activity today. Once per person per day; again is a no-op.

    Returns today's counters for the activity, with `cheered: true`.
    """
    viewer = await _living_viewer(session, payload)
    try:
        await cheer(session, activity_id, viewer)
    except NothingToCheer as exc:
        raise api_error(
            404, "nothing_to_cheer", "Nobody has logged this activity today yet, so there's no one to cheer"
        ) from exc
    await session.commit()
    return _as_out(await together_for_activity(session, activity_id, Period.TODAY, viewer), ActivityTogetherOut)


@router.delete("/activities/{activity_id}/cheers", response_model=ActivityTogetherOut)
async def uncheer_activity(
    activity_id: uuid.UUID,
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> ActivityTogetherOut:
    """Take back today's cheer (for a mis-tap). A no-op if there wasn't one."""
    viewer = await _living_viewer(session, payload)
    await uncheer(session, activity_id, viewer)
    await session.commit()
    return _as_out(await together_for_activity(session, activity_id, Period.TODAY, viewer), ActivityTogetherOut)


@router.get("/me/cheers", response_model=CheersReceivedPage)
async def my_cheers(
    days: int = Query(
        DEFAULT_CHEERS_DAYS, ge=1, le=MAX_CHEERS_DAYS, description="UTC days back, today included"
    ),
    page: PageParams = Depends(),
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> CheersReceivedPage:
    """Cheers the caller's logs received: per UTC day and activity they logged, how many other
    people cheered it. Counts only, never who."""
    viewer = _user_id(payload)
    found = await cheers_received(session, viewer, days, page.limit, page.offset)
    return CheersReceivedPage(
        items=[CheersReceivedOut(day=d, activity_id=a, cheers=c) for d, a, c in found.items],
        total=found.total,
        limit=page.limit,
        offset=page.offset,
        days=days,
        since=found.since,
        cheers=found.cheers,
        people=found.people,
    )
