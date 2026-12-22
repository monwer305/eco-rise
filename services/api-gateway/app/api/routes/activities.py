"""Activity catalogue, submissions and activity admin, passed through to activity-service.

Order matters: fixed paths (/my, /submissions) must come before /{activity_id}.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import require_bearer
from app.api.routes._forwarding import JSON_BODY
from app.services.activity import ActivityClient
from app.services.registry import get_activity_client

router = APIRouter(prefix="/activities", tags=["activities"])
authed = [Depends(require_bearer)]


@router.get("/", summary="Activity catalogue")
async def list_activities(request: Request, svc: ActivityClient = Depends(get_activity_client)) -> Response:
    return await svc.forward(request, "/activities/")


@router.post("/log", status_code=201, dependencies=authed, openapi_extra=JSON_BODY, summary="Log an activity")
async def log_activity(request: Request, svc: ActivityClient = Depends(get_activity_client)) -> Response:
    return await svc.forward(request, "/activities/log")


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
