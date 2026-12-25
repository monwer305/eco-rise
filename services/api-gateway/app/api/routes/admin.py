"""Admin endpoints of auth and community-service (roles are checked by those services)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import require_bearer
from app.api.schemas import FORBIDDEN, UNAUTHORIZED, VALIDATION, error, json_body, responses
from app.api.schemas.auth import RoleUpdate, UserPage
from app.api.schemas.circles import CircleReportPage
from app.api.schemas.common import Message
from app.api.schemas.community import CommunityGoal, CommunityGoalCreate, CommunityGoalUpdate, RecalculateResult
from app.api.schemas.params import EMAIL_FILTER, PAGE, ROLE_FILTER
from app.services.auth import AuthClient
from app.services.leaderboard import LeaderboardClient
from app.services.community_goal import GoalCache
from app.services.registry import get_auth_client, get_goal_cache, get_leaderboard_client

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_bearer)])
ADMIN = {**UNAUTHORIZED, **FORBIDDEN}


@router.get(
    "/users",
    openapi_extra={"parameters": [EMAIL_FILTER, ROLE_FILTER, *PAGE]},
    responses=responses(200, UserPage, "Matching users, newest first", {**ADMIN, **VALIDATION}),
    summary="List users (admin)",
)
async def list_users(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/admin/users")


@router.patch(
    "/users/{user_id}/roles",
    openapi_extra=json_body(RoleUpdate),
    responses=responses(
        200,
        Message,
        "`Role updated`",
        {
            **ADMIN,
            404: error("No such user (`not_found`)"),
            409: error(
                "The user is the only active super admin and the new role isn't super_admin "
                "(`last_super_admin`): make someone else a super admin first"
            ),
            **VALIDATION,
        },
    ),
    summary="Change a user's role (super admin)",
)
async def update_user_role(
    user_id: UUID, request: Request, auth: AuthClient = Depends(get_auth_client)
) -> Response:
    return await auth.forward(request, f"/admin/users/{user_id}/roles")


@router.post(
    "/leaderboard/recalculate",
    responses=responses(200, RecalculateResult, "The rebuild has started", ADMIN),
    summary="Rebuild leaderboard caches and snapshot (super admin)",
)
async def recalculate(request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)) -> Response:
    return await svc.forward(request, "/admin/leaderboard/recalculate")


_OVERLAP = {409: error("`goal_overlap`: another goal already covers part of this period")}


async def _goal_write(request: Request, path: str, svc: LeaderboardClient, goals: GoalCache) -> Response:
    response = await svc.forward(request, path)
    if response.status_code < 300:
        goals.invalidate()  # the next read shows the change at once (on this gateway instance)
    return response


@router.post(
    "/community/goals",
    status_code=201,
    openapi_extra=json_body(CommunityGoalCreate),
    responses=responses(201, CommunityGoal, "The new goal", {**ADMIN, **_OVERLAP, **VALIDATION}),
    summary="Set a community goal (super admin)",
)
async def create_goal(
    request: Request,
    svc: LeaderboardClient = Depends(get_leaderboard_client),
    goals: GoalCache = Depends(get_goal_cache),
) -> Response:
    return await _goal_write(request, "/admin/community/goals", svc, goals)


@router.patch(
    "/community/goals/{goal_id}",
    openapi_extra=json_body(CommunityGoalUpdate),
    responses=responses(
        200,
        CommunityGoal,
        "The changed goal",
        {
            **ADMIN,
            404: error("No such goal (`not_found`)"),
            409: error(
                "`goal_overlap`: another goal covers part of the new period; `goal_ended`: the goal has "
                "ended, so only its title may change"
            ),
            **VALIDATION,
        },
    ),
    summary="Change a community goal (super admin)",
)
async def update_goal(
    goal_id: UUID,
    request: Request,
    svc: LeaderboardClient = Depends(get_leaderboard_client),
    goals: GoalCache = Depends(get_goal_cache),
) -> Response:
    return await _goal_write(request, f"/admin/community/goals/{goal_id}", svc, goals)


# Reports about circles (ADR 0013). These work whether or not circles are switched on.
@router.get(
    "/circles/reports",
    openapi_extra={"parameters": PAGE},
    responses=responses(
        200, CircleReportPage, "The reports; never cached (`Cache-Control: no-store`)", {**ADMIN, **VALIDATION}
    ),
    summary="Reports about circles, open ones first (super admin; limit, offset)",
)
async def circle_reports(request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)) -> Response:
    return await svc.forward(request, "/admin/circles/reports")


@router.post(
    "/circles/reports/{report_id}/handled",
    status_code=204,
    responses=responses(
        204, None, "Handled (also when it already was)", {**ADMIN, 404: error("`report_not_found`"), **VALIDATION}
    ),
    summary="Mark a report handled (super admin)",
    description="Clears for good who reported and who was reported; the rest of the report stays.",
)
async def handle_circle_report(
    report_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/admin/circles/reports/{report_id}/handled")


@router.delete(
    "/circles/{circle_id}",
    status_code=204,
    responses=responses(204, None, "Closed", {**ADMIN, 404: error("No such circle (`not_found`)"), **VALIDATION}),
    summary="Close any circle (super admin); reports about it stay",
)
async def close_any_circle(
    circle_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/admin/circles/{circle_id}")
