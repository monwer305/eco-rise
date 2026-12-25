"""Circles, passed through to community-service (ADR 0013), which owns every rule.

While circles are switched off there (``CIRCLES_ENABLED``) it answers 404, and so do these. Bodies
are forwarded as they came: the service bounds each field, and ``MAX_BODY_BYTES`` the whole.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import require_bearer
from app.api.schemas import UNAUTHORIZED, VALIDATION, error, json_body, responses
from app.api.schemas.circles import Circle, CircleCreate, CircleLeave, CircleMemberPage, CirclePage, CircleRename
from app.api.schemas.params import PAGE
from app.services.leaderboard import LeaderboardClient
from app.services.registry import get_leaderboard_client

router = APIRouter(tags=["circles"], dependencies=[Depends(require_bearer)])

# A deliberate "try again later" from the service, passed through as it is (other 5xx: the usual 502).
NAMES_503 = frozenset({"names_unavailable"})
_NAMES_UNAVAILABLE = {503: error("`names_unavailable`: names can't be looked up just now; try again later")}

_ERRORS = {**UNAUTHORIZED, **VALIDATION}
_OFF = {404: error("`not_found`: circles are switched off")}
_NOT_FOUND = {404: error("`not_found`: no such circle, or the caller isn't in it (or circles are switched off)")}
_MEMBER = {**_ERRORS, **_NOT_FOUND}
_OWNER = {**_MEMBER, 403: error("`owner_only`: the caller is a member, but not the owner")}


@router.post(
    "/circles",
    status_code=201,
    openapi_extra=json_body(CircleCreate),
    responses=responses(
        201,
        Circle,
        "The new circle",
        {
            **_ERRORS,
            **_OFF,
            409: error(
                "`consent_outdated`, `display_name_required`, `too_many_owned_circles` (3) or `too_many_circles` (10)"
            ),
            **_NAMES_UNAVAILABLE,
        },
    ),
    summary="Start a circle, as its owner",
)
async def create_circle(request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)) -> Response:
    return await svc.forward(request, "/circles", pass_through_503=NAMES_503)


@router.get(
    "/circles",
    openapi_extra={"parameters": PAGE},
    responses=responses(200, CirclePage, "The caller's circles", {**_ERRORS, **_OFF}),
    summary="My circles (limit, offset)",
)
async def my_circles(request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)) -> Response:
    return await svc.forward(request, "/circles")


@router.get(
    "/circles/{circle_id}",
    responses=responses(200, Circle, "The circle", _MEMBER),
    summary="One of my circles",
)
async def one_circle(
    circle_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/circles/{circle_id}")


@router.patch(
    "/circles/{circle_id}",
    openapi_extra=json_body(CircleRename),
    responses=responses(200, Circle, "The renamed circle", _OWNER),
    summary="Rename a circle (its owner)",
)
async def rename_circle(
    circle_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/circles/{circle_id}")


@router.delete(
    "/circles/{circle_id}",
    status_code=204,
    responses=responses(204, None, "Closed", _OWNER),
    summary="Close a circle for everyone (its owner)",
)
async def close_circle(
    circle_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/circles/{circle_id}")


@router.get(
    "/circles/{circle_id}/members",
    openapi_extra={"parameters": PAGE},
    responses=responses(200, CircleMemberPage, "The members", _MEMBER),
    summary="Who is in the circle (limit, offset)",
)
async def circle_members(
    circle_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/circles/{circle_id}/members")


@router.post(
    "/circles/{circle_id}/leave",
    status_code=204,
    openapi_extra=json_body(CircleLeave, required=False),
    responses=responses(
        204,
        None,
        "Left",
        {
            **_MEMBER,
            404: error("`not_found`, or `successor_not_found`: that person isn't in this circle any more"),
            409: error("`successor_required`: an owner with other members names who takes over"),
        },
    ),
    summary="Leave a circle",
    description="An owner sends `successor_id`; an owner who is alone closes the circle by leaving.",
)
async def leave_circle(
    circle_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/circles/{circle_id}/leave")
