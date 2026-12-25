"""Circles, passed through to community-service (ADR 0013), which owns every rule.

While circles are switched off there (``CIRCLES_ENABLED``) it answers 404, and so do these. Bodies
are forwarded as they came: the service bounds each field, and ``MAX_BODY_BYTES`` the whole.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import require_bearer
from app.api.schemas import RATE_LIMITED, UNAUTHORIZED, VALIDATION, error, json_body, responses
from app.api.schemas.circles import (
    BlockPage,
    Circle,
    CircleChallengeCreate,
    CircleCreate,
    CircleInvite,
    CircleJoin,
    CircleDetail,
    CircleLeave,
    CircleMemberPage,
    CirclePage,
    CirclePairTotals,
    CircleReportCreate,
    CircleRemovalPage,
    CircleRename,
    InviteCode,
    InvitePreview,
    NewCircleChallenge,
    ReportableCirclePage,
)
from app.api.schemas.params import PAGE, idempotency_key, replayed
from app.services.leaderboard import LeaderboardClient
from app.services.registry import get_leaderboard_client

router = APIRouter(tags=["circles"], dependencies=[Depends(require_bearer)])

# Deliberate "try again later"s from the service, passed through as they are (other 5xx: the usual 502).
NAMES_503 = frozenset({"names_unavailable"})
ACTIVITIES_503 = frozenset({"activities_unavailable"})
_NAMES_UNAVAILABLE = {503: error("`names_unavailable`: names can't be looked up just now; try again later")}

_ERRORS = {**UNAUTHORIZED, **VALIDATION}
_START_KEY = idempotency_key(
    "Optional; recommended for apps. A key you make once per circle (e.g. a UUID) and send again on retries: "
    "a retry returns the circle it started, with 200 and `Idempotent-Replayed: true`, instead of starting another."
)
_OFF = {404: error("`not_found`: circles are switched off")}
_NOT_FOUND = {404: error("`not_found`: no such circle, or the caller isn't in it (or circles are switched off)")}
_MEMBER = {**_ERRORS, **_NOT_FOUND}
_NO_INVITE = {404: error("`invite_not_found`: any code that doesn't work, whatever the reason (or circles are off)")}
_NOT_YOURSELF = {409: error("`not_yourself`")}
_NO_MEMBER = {404: error("`not_found`, or `member_not_found`: that person isn't in this circle any more")}
_OWNER = {**_MEMBER, 403: error("`owner_only`: the caller is a member, but not the owner")}


@router.post(
    "/circles",
    status_code=201,
    openapi_extra={**json_body(CircleCreate), "parameters": [_START_KEY]},
    responses=responses(
        201,
        Circle,
        "The new circle",
        {
            **_ERRORS,
            **_OFF,
            200: {
                "description": "The circle this `Idempotency-Key` already started",
                "model": Circle,
                "headers": replayed("`true`: nothing new was started"),
            },
            400: error("`invalid_idempotency_key` (1-255 printable characters, no spaces)"),
            409: error(
                "`consent_outdated`, `display_name_required`, `too_many_owned_circles` (3), `too_many_circles` (10), "
                "or `idempotency_key_reused`: this key already started a circle whose name or time zone isn't this one"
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


@router.get(  # before /circles/{circle_id}, which would match it
    "/circles/reportable",
    openapi_extra={"parameters": PAGE},
    responses=responses(200, ReportableCirclePage, "Circles the caller can report from outside", {**_ERRORS, **_OFF}),
    summary="Circles I was removed from in the last 30 days and can still report (limit, offset)",
)
async def reportable_circles(request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)) -> Response:
    return await svc.forward(request, "/circles/reportable")


@router.get(
    "/circles/{circle_id}",
    responses=responses(200, CircleDetail, "The circle and its numbers", _MEMBER),
    summary="One of my circles, with what it did this week and last, and its challenges",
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
            404: error(
                "`not_found`; `successor_not_found` or, from `report`, `member_not_found`: "
                "that person isn't in this circle any more"
            ),
            409: error(
                "`successor_required`: an owner with other members names who takes over; "
                "from `report`: `not_yourself`, `too_many_open_reports` (20)"
            ),
            **RATE_LIMITED,
        },
    ),
    summary="Leave a circle",
    description="An owner sends `successor_id`; an owner who is alone closes the circle by leaving. "
    "With `report`, all or nothing: refused, they haven't left. Reporting has 10 tries a minute.",
)
async def leave_circle(
    circle_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/circles/{circle_id}/leave")


@router.put(
    "/circles/{circle_id}/pair-totals",
    openapi_extra=json_body(CirclePairTotals),
    responses=responses(
        200,
        Circle,
        "The circle, with the caller's own answer",
        {
            **_MEMBER,
            409: error(
                "`pair_changed`: `other_member_id` isn't the only other member, so nothing changed: show who is in "
                "the circle now and ask again; `not_a_pair`: only a circle of two people needs this"
            ),
        },
    ),
    summary="In a circle of two: agree to show its numbers, or withdraw",
    description="They show once both agreed; the answer never says what the other person chose. "
    "Both agreements end when anyone joins or leaves.",
)
async def show_pair_totals(
    circle_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/circles/{circle_id}/pair-totals")


@router.put(
    "/circles/{circle_id}/invite",
    responses=responses(200, CircleInvite, "The new invite; never cached (`Cache-Control: no-store`)", _OWNER),
    summary="A new invite code (the owner); the one before stops working",
)
async def replace_invite(
    circle_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/circles/{circle_id}/invite")


@router.delete(
    "/circles/{circle_id}/invite",
    status_code=204,
    responses=responses(204, None, "No invite works any more", _OWNER),
    summary="End the invite (the owner)",
)
async def revoke_invite(
    circle_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/circles/{circle_id}/invite")


@router.post(
    "/circles/invites/preview",
    openapi_extra=json_body(InviteCode),
    responses=responses(
        200, InvitePreview, "Whose circle it is", {**_ERRORS, **_NO_INVITE, **RATE_LIMITED, **_NAMES_UNAVAILABLE}
    ),
    summary="See whose circle a code opens, before joining",
)
async def preview_invite(request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)) -> Response:
    response = await svc.forward(request, "/circles/invites/preview", pass_through_503=NAMES_503)
    response.headers["Cache-Control"] = "no-store"  # names of people, shown to someone outside the circle
    return response


@router.post(
    "/circles/join",
    status_code=201,
    openapi_extra=json_body(CircleJoin),
    responses=responses(
        201,
        Circle,
        "Joined",
        {
            **_ERRORS,
            **_NO_INVITE,
            409: error(
                "`consent_outdated`, `display_name_required`, `too_many_circles` (10) or `circle_full` (50 members)"
            ),
            **RATE_LIMITED,
            **_NAMES_UNAVAILABLE,
        },
        also={200: {"model": Circle, "description": "Already a member; nothing changed"}},
    ),
    summary="Join the circle a code opens",
)
async def join_circle(request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)) -> Response:
    return await svc.forward(request, "/circles/join", pass_through_503=NAMES_503)


@router.delete(
    "/circles/{circle_id}/members/{member_id}",
    status_code=204,
    responses=responses(204, None, "Removed", {**_OWNER, **_NO_MEMBER, **_NOT_YOURSELF}),
    summary="Remove a member (the owner); they can't join again until it is lifted",
)
async def remove_member(
    circle_id: UUID, member_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/circles/{circle_id}/members/{member_id}")


@router.get(
    "/circles/{circle_id}/removals",
    openapi_extra={"parameters": PAGE},
    responses=responses(200, CircleRemovalPage, "The removals", _OWNER),
    summary="Who was removed (the owner; limit, offset)",
)
async def list_removals(
    circle_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/circles/{circle_id}/removals")


@router.delete(
    "/circles/{circle_id}/removals/{removal_id}",
    status_code=204,
    responses=responses(204, None, "Lifted", {**_OWNER, 404: error("`not_found` or `removal_not_found`")}),
    summary="Let someone who was removed join again (the owner)",
)
async def lift_removal(
    circle_id: UUID, removal_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/circles/{circle_id}/removals/{removal_id}")


@router.post(
    "/circles/{circle_id}/members/{member_id}/block",
    status_code=204,
    responses=responses(204, None, "Blocked (also when they already were)", {**_ERRORS, **_NO_MEMBER, **_NOT_YOURSELF}),
    summary="Block a member: neither sees the other's name, in any circle",
)
async def block_member(
    circle_id: UUID, member_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/circles/{circle_id}/members/{member_id}/block")


@router.get(
    "/blocks",
    openapi_extra={"parameters": PAGE},
    responses=responses(200, BlockPage, "The caller's blocks", {**_ERRORS, **_OFF}),
    summary="People I blocked (limit, offset)",
)
async def list_blocks(request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)) -> Response:
    return await svc.forward(request, "/blocks")


@router.delete(
    "/blocks/{block_id}",
    status_code=204,
    responses=responses(204, None, "Unblocked", {**_ERRORS, 404: error("`block_not_found` (or circles are off)")}),
    summary="Take a block back",
)
async def unblock(
    block_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/blocks/{block_id}")


@router.post(
    "/circles/{circle_id}/reports",
    status_code=204,
    openapi_extra=json_body(CircleReportCreate),
    responses=responses(
        204,
        None,
        "Reported (also when the caller has an open report about the same)",
        {
            **_ERRORS,
            **_NO_MEMBER,
            409: error("`not_yourself`, or `too_many_open_reports` (20)"),
            **RATE_LIMITED,
        },
    ),
    summary="Report the circle, or a member of it, to the operators",
    description="Nobody in the circle is told. Someone the owner removed can report the circle, not a member, for 30 days.",
)
async def report(
    circle_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/circles/{circle_id}/reports")


@router.post(
    "/circles/{circle_id}/challenges",
    status_code=201,
    openapi_extra=json_body(CircleChallengeCreate),
    responses=responses(
        201,
        NewCircleChallenge,
        "The new challenge",
        {
            **_OWNER,
            409: error("`challenge_running`: the circle has one that isn't over"),
            422: error("`validation_error`, or `activity_unavailable`: no such activity, or a retired one"),
            **RATE_LIMITED,
            503: error("`activities_unavailable`: the activity can't be looked up just now; try again later"),
        },
    ),
    summary="Start a shared challenge at the circle's next midnight (its owner; 10 tries a minute)",
)
async def create_challenge(
    circle_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/circles/{circle_id}/challenges", pass_through_503=ACTIVITIES_503)


@router.delete(
    "/circles/{circle_id}/challenges/{challenge_id}",
    status_code=204,
    responses=responses(
        204,
        None,
        "Cancelled, and deleted with what was counted",
        {**_OWNER, 404: error("`not_found`, or `challenge_not_found`: also when it is over or cancelled already")},
    ),
    summary="Call a challenge off (the owner)",
)
async def cancel_challenge(
    circle_id: UUID, challenge_id: UUID, request: Request, svc: LeaderboardClient = Depends(get_leaderboard_client)
) -> Response:
    return await svc.forward(request, f"/circles/{circle_id}/challenges/{challenge_id}")
