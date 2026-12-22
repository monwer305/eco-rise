"""Activity catalogue, submissions and activity admin, passed through to activity-service.

Order matters: fixed paths (/my, /submissions) must come before /{activity_id}.
"""

from __future__ import annotations

import json
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import require_bearer
from app.api.routes._forwarding import JSON_BODY
from app.services.activity import ActivityClient
from app.services.leaderboard import LeaderboardClient
from app.services.registry import get_activity_client, get_leaderboard_client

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


@router.get("/", summary="Activity catalogue")
async def list_activities(request: Request, svc: ActivityClient = Depends(get_activity_client)) -> Response:
    return await svc.forward(request, "/activities/")


@router.post(
    "/log",
    status_code=201,
    dependencies=authed,
    openapi_extra={**JSON_BODY, "parameters": [IDEMPOTENCY_KEY_PARAM]},
    summary="Log an activity",
    description=(
        "The logged submission, plus `together`: today's counters for the same activity "
        "(`people`, `others` = everyone but you, `logs`, `impact`), so the app can say "
        "\"you and 213 others did this today\". `together` is null when the counters are "
        "unavailable; the log itself has still succeeded.\n\n"
        "An activity can have light limits (`daily_limit`, `cooldown_seconds`): logging past one "
        "is a 429 with code `daily_limit_reached` or `cooldown_active`, a kind message to show "
        "as is, and `Retry-After`."
    ),
)
async def log_activity(
    request: Request,
    svc: ActivityClient = Depends(get_activity_client),
    community: LeaderboardClient = Depends(get_leaderboard_client),
) -> Response:
    response = await svc.forward(request, "/activities/log")
    if response.status_code != 201:
        return response
    submission = json.loads(response.body)
    try:
        activity_id = UUID(str(submission.get("activity_id")))
    except (AttributeError, ValueError):
        return response  # not the shape we know: pass it through untouched
    submission["together"] = await community.together_today(request, activity_id)
    headers = {k: v for k, v in response.headers.items() if k.lower() not in ("content-length", "content-type")}
    return Response(json.dumps(submission), status_code=201, headers=headers, media_type="application/json")


@router.get("/my", dependencies=authed, summary="My submissions")
async def my_submissions(request: Request, svc: ActivityClient = Depends(get_activity_client)) -> Response:
    return await svc.forward(request, "/activities/my")


@router.get("/my/stats", dependencies=authed, summary="My points and submission count")
async def my_stats(request: Request, svc: ActivityClient = Depends(get_activity_client)) -> Response:
    return await svc.forward(request, "/activities/my/stats")


# --- admin (role checked by activity-service) ---


@router.get("/submissions", dependencies=authed, tags=["admin"], summary="Review submissions (admin)")
async def list_submissions(request: Request, svc: ActivityClient = Depends(get_activity_client)) -> Response:
    return await svc.forward(request, "/activities/submissions")


@router.post("/", status_code=201, dependencies=authed, openapi_extra=JSON_BODY, tags=["admin"], summary="Create an activity (admin)")
async def create_activity(request: Request, svc: ActivityClient = Depends(get_activity_client)) -> Response:
    return await svc.forward(request, "/activities/")


@router.get("/{activity_id}", summary="One activity")
async def get_activity(
    activity_id: UUID, request: Request, svc: ActivityClient = Depends(get_activity_client)
) -> Response:
    return await svc.forward(request, f"/activities/{activity_id}")


@router.put("/{activity_id}", dependencies=authed, openapi_extra=JSON_BODY, tags=["admin"], summary="Update an activity (admin)")
async def update_activity(
    activity_id: UUID, request: Request, svc: ActivityClient = Depends(get_activity_client)
) -> Response:
    return await svc.forward(request, f"/activities/{activity_id}")


@router.patch("/{activity_id}/activate", dependencies=authed, tags=["admin"], summary="Activate or deactivate: ?is_active=true|false (admin)")
async def activate_activity(
    activity_id: UUID, request: Request, svc: ActivityClient = Depends(get_activity_client)
) -> Response:
    return await svc.forward(request, f"/activities/{activity_id}/activate")


@router.delete("/{activity_id}", status_code=204, dependencies=authed, tags=["admin"], summary="Delete an activity (admin)")
async def delete_activity(
    activity_id: UUID, request: Request, svc: ActivityClient = Depends(get_activity_client)
) -> Response:
    return await svc.forward(request, f"/activities/{activity_id}")
