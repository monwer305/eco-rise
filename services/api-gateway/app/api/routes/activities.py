"""Activity catalogue, submissions and activity admin, passed through to activity-service.

Order matters: fixed paths (/my, /submissions) must come before /{activity_id}.
"""

from __future__ import annotations

import asyncio
import json
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import require_bearer
from app.api.schemas import FORBIDDEN, RETRY_AFTER, UNAUTHORIZED, VALIDATION, error, json_body, responses
from app.api.schemas.activities import (
    Activity,
    ActivityCreate,
    ActivityPage,
    ActivityUpdate,
    LoggedSubmission,
    LogRequest,
    MyStats,
    MySubmissionPage,
    SubmissionPage,
)
from app.api.schemas.params import ACTIVITY_FILTER, IS_ACTIVE, PAGE, USER_FILTER
from app.services.activity import ActivityClient
from app.services.leaderboard import LeaderboardClient
from app.services.community_goal import GoalCache
from app.services.registry import get_activity_client, get_goal_cache, get_leaderboard_client
from app.services.together import with_this_log

router = APIRouter(prefix="/activities", tags=["activities"])
authed = [Depends(require_bearer)]

IDEMPOTENCY_KEY_PARAM = {
    "name": "Idempotency-Key",
    "in": "header",
    "required": False,
    "schema": {"type": "string", "maxLength": 255},
    "description": (
        "Optional; recommended for apps. A key you make once per log (e.g. a UUID) and send again "
        "on retries: a retry returns the first log, with `Idempotent-Replayed: true`, instead of "
        "counting twice. Reusing a key for a different log is a 409 `idempotency_key_reused`."
    ),
}
NOT_FOUND = {404: error("No such activity (`not_found`)")}
ADMIN = {**UNAUTHORIZED, **FORBIDDEN}
TITLE_TAKEN = {409: error("`conflict`: another activity has this title")}


@router.get(
    "/",
    openapi_extra={"parameters": PAGE},
    responses=responses(200, ActivityPage, "The catalogue", VALIDATION),
    summary="Activity catalogue",
)
async def list_activities(request: Request, svc: ActivityClient = Depends(get_activity_client)) -> Response:
    return await svc.forward(request, "/activities/")


@router.post(
    "/log",
    status_code=201,
    dependencies=authed,
    openapi_extra={**json_body(LogRequest), "parameters": [IDEMPOTENCY_KEY_PARAM]},
    responses=responses(
        201,
        LoggedSubmission,
        "Logged (or, for a retried `Idempotency-Key`, the first log again)",
        {
            400: error("`invalid_idempotency_key` (1-255 printable characters, no spaces) or a bad token"),
            **UNAUTHORIZED,
            404: error("No such active activity (`not_found`)"),
            409: error("`idempotency_key_reused`: this key was used for a different log"),
            **VALIDATION,
            429: error(
                "`daily_limit_reached` or `cooldown_active` (a kind message to show as is), or `rate_limited`",
                headers=RETRY_AFTER,
            ),
        },
        headers={
            "Idempotent-Replayed": {
                "description": "`true` when this is the first log returned again for a retried key",
                "schema": {"type": "string", "enum": ["true"]},
            }
        },
    ),
    summary="Log an activity",
    description=(
        "The logged submission, plus `together`: today's counters for the same activity "
        "(`people`, `others` = everyone but you, `logs`, `impact`), so the app can say "
        "\"you and 213 others did this today\". When `together.includes_this_log` is true "
        "(normally), `people`, `logs` and `impact` include this log and your earlier ones today, "
        "however soon you ask; `others`, `others_logs` and `others_impact` are everyone but you. "
        "`today` is your own day for this activity (this log included). `together` is null when "
        "the counters are unavailable; the log itself has still succeeded.\n\n"
        "`goal_contribution` is what this log adds to the community goal covering its day "
        "(`amount` in the goal's metric, 0 when the log has none in it); null without such a goal "
        "or when the goal is unavailable.\n\n"
        "An activity can have light limits (`daily_limit`, `cooldown_seconds`): logging past one "
        "is a 429 with code `daily_limit_reached` or `cooldown_active`, a kind message to show "
        "as is, and `Retry-After`."
    ),
)
async def log_activity(
    request: Request,
    svc: ActivityClient = Depends(get_activity_client),
    community: LeaderboardClient = Depends(get_leaderboard_client),
    goals: GoalCache = Depends(get_goal_cache),
) -> Response:
    response = await svc.forward(request, "/activities/log")
    if response.status_code != 201:
        return response
    submission = json.loads(response.body)
    try:
        activity_id = UUID(str(submission.get("activity_id")))
    except (AttributeError, ValueError):
        return response  # not the shape we know: pass it through untouched
    together, submission["goal_contribution"] = await asyncio.gather(
        community.together_today(request, activity_id), goals.contribution(submission)
    )
    submission["together"] = with_this_log(together, submission.get("today"))
    headers = {k: v for k, v in response.headers.items() if k.lower() not in ("content-length", "content-type")}
    return Response(json.dumps(submission), status_code=201, headers=headers, media_type="application/json")


@router.get(
    "/my",
    dependencies=authed,
    openapi_extra={"parameters": PAGE},
    responses=responses(200, MySubmissionPage, "The caller's logs, newest first", {**UNAUTHORIZED, **VALIDATION}),
    summary="My submissions",
)
async def my_submissions(request: Request, svc: ActivityClient = Depends(get_activity_client)) -> Response:
    return await svc.forward(request, "/activities/my")


@router.get(
    "/my/stats",
    dependencies=authed,
    responses=responses(200, MyStats, "Totals over all the caller's logs", UNAUTHORIZED),
    summary="My points and submission count",
)
async def my_stats(request: Request, svc: ActivityClient = Depends(get_activity_client)) -> Response:
    return await svc.forward(request, "/activities/my/stats")


# --- admin (role checked by activity-service) ---


@router.get(
    "/submissions",
    dependencies=authed,
    tags=["admin"],
    openapi_extra={"parameters": [USER_FILTER, ACTIVITY_FILTER, *PAGE]},
    responses=responses(200, SubmissionPage, "Matching submissions, newest first", {**ADMIN, **VALIDATION}),
    summary="Review submissions (admin)",
)
async def list_submissions(request: Request, svc: ActivityClient = Depends(get_activity_client)) -> Response:
    return await svc.forward(request, "/activities/submissions")


@router.post(
    "/",
    status_code=201,
    dependencies=authed,
    openapi_extra=json_body(ActivityCreate),
    tags=["admin"],
    responses=responses(201, Activity, "The new activity", {**ADMIN, **TITLE_TAKEN, **VALIDATION}),
    summary="Create an activity (admin)",
)
async def create_activity(request: Request, svc: ActivityClient = Depends(get_activity_client)) -> Response:
    return await svc.forward(request, "/activities/")


@router.get(
    "/{activity_id}",
    responses=responses(200, Activity, "The activity", {**NOT_FOUND, **VALIDATION}),
    summary="One activity",
)
async def get_activity(
    activity_id: UUID, request: Request, svc: ActivityClient = Depends(get_activity_client)
) -> Response:
    return await svc.forward(request, f"/activities/{activity_id}")


@router.put(
    "/{activity_id}",
    dependencies=authed,
    openapi_extra=json_body(ActivityUpdate),
    tags=["admin"],
    responses=responses(200, Activity, "The updated activity", {**ADMIN, **NOT_FOUND, **TITLE_TAKEN, **VALIDATION}),
    summary="Update an activity (admin)",
)
async def update_activity(
    activity_id: UUID, request: Request, svc: ActivityClient = Depends(get_activity_client)
) -> Response:
    return await svc.forward(request, f"/activities/{activity_id}")


@router.patch(
    "/{activity_id}/activate",
    dependencies=authed,
    tags=["admin"],
    openapi_extra={"parameters": [IS_ACTIVE]},
    responses=responses(
        200, Activity, "The activity", {**ADMIN, **NOT_FOUND, 422: error("`is_active` missing or not a boolean")}
    ),
    summary="Activate or deactivate: ?is_active=true|false (admin)",
)
async def activate_activity(
    activity_id: UUID, request: Request, svc: ActivityClient = Depends(get_activity_client)
) -> Response:
    return await svc.forward(request, f"/activities/{activity_id}/activate")


@router.delete(
    "/{activity_id}",
    status_code=204,
    dependencies=authed,
    tags=["admin"],
    responses=responses(
        204, None, "Deleted", {**ADMIN, **NOT_FOUND, 409: error("`conflict`: it has submissions; deactivate it instead")}
    ),
    summary="Delete an activity (admin)",
)
async def delete_activity(
    activity_id: UUID, request: Request, svc: ActivityClient = Depends(get_activity_client)
) -> Response:
    return await svc.forward(request, f"/activities/{activity_id}")
