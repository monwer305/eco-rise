"""Shared "together" counters (public), passed through to community-service's /community.

People appear only as counts. An optional bearer token makes `others` leave the caller out;
cheering needs one.
Order matters: /activities before /activities/{activity_id}.
"""

from __future__ import annotations

import json
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse

from app.api.deps import require_bearer
from app.api.schemas import UNAUTHORIZED, VALIDATION, error, responses
from app.api.schemas.community import (
    ActivityTogether,
    ActivityTogetherPage,
    CommunityActivity,
    CurrentCommunityGoal,
    RecentGroupPage,
    Together,
)
from app.api.schemas.params import PAGE, PERIOD
from app.services.leaderboard import LeaderboardClient
from app.services.activity_names import ActivityNames
from app.services import community_recent
from app.services.community_goal import GoalCache
from app.services.community_recent import RecentCache
from app.services.registry import get_activity_names, get_goal_cache, get_leaderboard_client, get_recent_cache

router = APIRouter(prefix="/community", tags=["community"])

# On purpose: a token that's sent but invalid (expired, say) is the client's signal to refresh,
# not something to silently answer anonymously.
_BAD_TOKEN = "A token was sent but isn't valid (`unauthorized`): refresh it, or send none to read anonymously"
_BAD_TOKEN_NOTE = (
    "The token is optional, but one that is sent and invalid (e.g. expired) is a 401 "
    "`unauthorized`, so the app knows to refresh it; send none to read anonymously."
)


async def with_names(response: Response, names: ActivityNames, *, many: bool) -> Response:
    """Add ``title`` and ``category`` to a 200 feed answer (one cached catalogue lookup for the
    whole page, never a call per row); anything else is returned untouched."""
    if response.status_code != 200:
        return response
    try:
        body = json.loads(response.body)
        items = body["items"] if many else [body]
        ids = {str(item["activity_id"]) for item in items}
    except (ValueError, KeyError, TypeError):
        return response  # not the shape we know: pass it on as it came
    found = await names.lookup(ids)
    for item in items:
        names.add_names(item, found)
    headers = {k: v for k, v in response.headers.items() if k.lower() not in ("content-length", "content-type")}
    return Response(json.dumps(body), status_code=200, headers=headers, media_type="application/json")


@router.get(
    "/impact",
    openapi_extra={"parameters": [PERIOD]},
    responses=responses(200, Together, "Everyone's counters over the period", VALIDATION),
    summary="Everyone together: people, logs and impact (period=today|week|month|all)",
)
async def impact(request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)) -> Response:
    return await svc.forward(request, "/community/impact")


@router.get(
    "/goal",
    responses=responses(200, CurrentCommunityGoal, "The community goal, or `{\"goal\": null}`", {}),
    summary="The community goal: today's, else one that ended in the last 3 days",
    description=(
        "One shared target for everyone over a period, in one impact metric. `progress` is everyone's "
        "impact in that metric over the period (it may exceed `target`), once enough people contributed: see "
        "`progress_shown`; `state` is `reached` once "
        "progress >= target, else `ended` after `ends_on`, else `in_progress`. Kept by the gateway for "
        "about 30 seconds, so a new log shows up in `progress` a little later."
    ),
)
async def goal(goals: GoalCache = Depends(get_goal_cache)) -> Response:
    return JSONResponse(await goals.get())


@router.get(
    "/recent",
    responses=responses(200, RecentGroupPage, "Recent groups; `items` may be empty", VALIDATION),
    summary="Recent activity: how many people did each activity lately (groups only, never who)",
    description=(
        "Per activity and window, the number of different people: `last_hour` (10 to 70 minutes ago) "
        "first, then `earlier` (up to 24 hours ago). Only groups of a few people or more, and nothing "
        "from the last 10 minutes. Each item has the activity's `title` and `category` (null when it's "
        "no longer listed). The same for everyone (no token needed; one sent is ignored); kept by the "
        "gateway for about 30 seconds."
    ),
)
async def recent(
    limit: int = Query(
        community_recent.DEFAULT_LIMIT, ge=1, le=community_recent.MAX_LIMIT, description="Groups to return"
    ),
    cache: RecentCache = Depends(get_recent_cache),
    names: ActivityNames = Depends(get_activity_names),
) -> Response:
    items = await cache.get(limit)
    found = await names.lookup({str(item["activity_id"]) for item in items})
    for item in items:
        names.add_names(item, found)
    return JSONResponse({"items": items, "total": len(items), "limit": limit, "offset": 0})


@router.get(
    "/activities",
    openapi_extra={"parameters": [PERIOD, *PAGE]},
    responses=responses(
        200,
        ActivityTogetherPage,
        "Activities done in the period",
        {401: error(_BAD_TOKEN), **VALIDATION},
    ),
    summary="Per activity, most people first (period, limit, offset)",
    description=(
        "Each item has the activity's `title` and `category` (null when it's no longer listed). "
        "With a token, each item's `others` leaves the caller out and `cheered` says whether they "
        "cheered it today; both are null without one. " + _BAD_TOKEN_NOTE
    ),
)
async def activities(
    request: Request,
    svc: LeaderboardClient = Depends(get_leaderboard_client),
    names: ActivityNames = Depends(get_activity_names),
) -> Response:
    return await with_names(await svc.forward(request, "/community/activities"), names, many=True)


@router.get(
    "/activities/{activity_id}",
    openapi_extra={"parameters": [PERIOD]},
    responses=responses(
        200,
        CommunityActivity,
        "The activity's counters (zero if nobody did it); `others` and `cheered` need a token",
        {401: error(_BAD_TOKEN), **VALIDATION},
    ),
    summary="One activity: people, others (with a token), logs and impact (period)",
    description="With the activity's `title` and `category` (null when it's no longer listed). " + _BAD_TOKEN_NOTE,
)
async def activity(
    activity_id: UUID,
    request: Request,
    svc: LeaderboardClient = Depends(get_leaderboard_client),
    names: ActivityNames = Depends(get_activity_names),
) -> Response:
    return await with_names(await svc.forward(request, f"/community/activities/{activity_id}"), names, many=False)


@router.post(
    "/activities/{activity_id}/cheers",
    dependencies=[Depends(require_bearer)],
    responses=responses(
        200,
        ActivityTogether,
        "Today's counters, with `cheered: true`",
        {**UNAUTHORIZED, 404: error("`nothing_to_cheer`: nobody has logged it today"), **VALIDATION},
    ),
    summary="Cheer everyone who did this activity today (once a day; again is a no-op)",
    description=(
        "Returns today's counters for the activity, with `cheers` and `cheered: true`. "
        "404 `nothing_to_cheer` when nobody has logged it today."
    ),
)
async def cheer(
    activity_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/community/activities/{activity_id}/cheers")


@router.delete(
    "/activities/{activity_id}/cheers",
    dependencies=[Depends(require_bearer)],
    responses=responses(200, ActivityTogether, "Today's counters, with `cheered: false`", {**UNAUTHORIZED, **VALIDATION}),
    summary="Take back today's cheer for this activity",
)
async def uncheer(
    activity_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/community/activities/{activity_id}/cheers")
