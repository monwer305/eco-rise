"""Endpoints that combine several services."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse

from eco_common.errors import api_error
from eco_common.personal_data import PERSONAL_DATA_SERVICES

from app.api.deps import require_bearer
from app.api.schemas import UNAUTHORIZED, VALIDATION, error, json_body, responses
from app.api.routes.community import with_names
from app.api.schemas.activities import Favourites, FavouritesUpdate
from app.api.schemas.community import CheersReceivedPage
from app.api.schemas.gateway import Export, Summary
from app.api.schemas.milestones import MyMilestones
from app.api.schemas.params import CHEERS_DAYS, PAGE
from app.api.schemas.story import Story
from app.services.activity_names import ActivityNames
from app.logging_config import get_gateway_logger
from app.services.activity import ActivityClient
from app.services.auth import AuthClient
from app.services.http_client import ServiceClient
from app.services.leaderboard import LeaderboardClient
from app.services.registry import (
    get_activity_client,
    get_activity_names,
    get_auth_client,
    get_leaderboard_client,
    personal_data_client,
)

router = APIRouter(tags=["gateway"])
log = get_gateway_logger(__name__)


@router.get(
    "/me/summary",
    dependencies=[Depends(require_bearer)],
    # Documented only: the dict is returned as built (response_model=None: no filtering).
    response_model=None,
    responses=responses(200, Summary, "Profile, stats and rank", UNAUTHORIZED),
    summary="Profile, stats and rank in one call",
)
async def get_summary(
    request: Request,
    auth: AuthClient = Depends(get_auth_client),
    activity: ActivityClient = Depends(get_activity_client),
    leaderboard: LeaderboardClient = Depends(get_leaderboard_client),
) -> dict[str, Any]:
    """Calls the three services concurrently.

    The profile is required: its error (e.g. 401 for a bad token) is the response. Stats and
    rank are optional: if their service fails, the field is null and listed in ``unavailable``,
    so one slow or broken service doesn't take the whole page down.
    """

    profile, stats, rank = await asyncio.gather(
        auth.verify(request),
        activity.my_stats(request),
        leaderboard.me(request),
        return_exceptions=True,
    )
    if isinstance(profile, BaseException):
        raise profile

    unavailable: list[str] = []
    parts: dict[str, Any] = {}
    for name, result in (("activity_stats", stats), ("leaderboard", rank)):
        if isinstance(result, HTTPException):
            log.warning("Summary part unavailable", extra={"part": name, "status": result.status_code})
            unavailable.append(name)
            parts[name] = None
        elif isinstance(result, BaseException):
            raise result
        else:
            parts[name] = result
    return {"profile": profile, **parts, "unavailable": unavailable}


@router.get(
    "/me/favourites",
    dependencies=[Depends(require_bearer)],
    responses=responses(200, Favourites, "My favourite activities, in my order", UNAUTHORIZED),
    summary="My favourite activities",
    description="The same fields as a catalogue item. Activities no longer listed are left out "
    "(they're back if listed again).",
)
async def get_my_favourites(request: Request, activity: ActivityClient = Depends(get_activity_client)) -> Response:
    return await activity.forward(request, "/activities/my/favourites")


@router.put(
    "/me/favourites",
    dependencies=[Depends(require_bearer)],
    openapi_extra=json_body(FavouritesUpdate),
    responses=responses(
        200,
        Favourites,
        "The new list, as GET returns it",
        {
            **UNAUTHORIZED,
            422: error(
                "`validation_error` (more than 12, a duplicate, another field) or `unknown_activity`: "
                "an id that isn't an activity listed now (nothing is saved)"
            ),
        },
    ),
    summary="Replace my favourite activities (`{activity_ids}`, at most 12)",
    description="The whole list, in order; `[]` clears it. Favourites whose activity is no longer "
    "listed (which GET leaves out) are kept after it while the total stays within 12.",
)
async def put_my_favourites(request: Request, activity: ActivityClient = Depends(get_activity_client)) -> Response:
    return await activity.forward(request, "/activities/my/favourites")


@router.get(
    "/me/cheers",
    dependencies=[Depends(require_bearer)],
    openapi_extra={"parameters": [CHEERS_DAYS, *PAGE]},
    responses=responses(
        200, CheersReceivedPage, "Cheers my logs received, newest day first", {**UNAUTHORIZED, **VALIDATION}
    ),
    summary="Cheers I received: per day and activity I logged, how many others cheered it",
    description=(
        "For each UTC day and activity the caller logged in the last `days` (default 30, at most "
        "365): how many *other* people cheered that activity that day (a cheer is for everyone who "
        "did it that day, so it counts whenever in the day you logged). Only items with cheers, "
        "newest day first, with the activity's `title` and `category`. `cheers` and `people` "
        "add up the whole window. Counts only: never who cheered."
    ),
)
async def get_my_cheers(
    request: Request,
    leaderboard: LeaderboardClient = Depends(get_leaderboard_client),
    names: ActivityNames = Depends(get_activity_names),
) -> Response:
    return await with_names(await leaderboard.forward(request, "/community/me/cheers"), names, many=True)


async def _part(client: ServiceClient, request: Request, path: str, fields: dict[str, type]) -> dict[str, Any]:
    """The JSON object at ``path``. A 200 with anything else is a failure of that service, like a 5xx."""
    try:
        body = await client.get_json(request, path)
    except ValueError:  # not JSON
        body = None
    if not isinstance(body, dict) or not all(isinstance(body.get(name), kind) for name, kind in fields.items()):
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Upstream service error")
    return body


@router.get(
    "/me/milestones",
    dependencies=[Depends(require_bearer)],
    response_model=None,  # documented only, like /me/summary
    responses=responses(200, MyMilestones, "Newest first; never cached (`Cache-Control: no-store`)", UNAUTHORIZED),
    summary="What I reached, and what everyone reached together",
    description="The caller's own: weeks they took part in (a total that only grows; there is no streak) and the "
    "logs, weeks and impact they reached; and what everyone reached together. Always the same after a quiet time. "
    "If one part can't be loaded, it is null and named in `unavailable`.",
)
async def get_my_milestones(
    request: Request,
    response: Response,
    activity: ActivityClient = Depends(get_activity_client),
    leaderboard: LeaderboardClient = Depends(get_leaderboard_client),
) -> dict[str, Any]:
    """Both services concurrently. activity-service checks the token with auth-service, so its 401 is
    the answer; a 401 only from community-service is a fault there, and costs only its part."""
    own, together = await asyncio.gather(
        _part(activity, request, "/activities/my/milestones", {"weeks": dict, "personal": list}),
        _part(leaderboard, request, "/community/me/milestones", {"reached": list, "next": list}),
        return_exceptions=True,
    )
    failed: dict[str, HTTPException] = {}
    for name, result in (("personal", own), ("shared", together)):
        if isinstance(result, HTTPException):
            failed[name] = result
        elif isinstance(result, BaseException):
            raise result
    if "personal" in failed and failed["personal"].status_code == status.HTTP_401_UNAUTHORIZED:
        raise failed["personal"]
    if len(failed) == 2:
        raise failed["shared" if failed["shared"].status_code == status.HTTP_401_UNAUTHORIZED else "personal"]
    for name, exc in failed.items():
        log.warning("Milestones part unavailable", extra={"part": name, "status": exc.status_code})
    response.headers["Cache-Control"] = "no-store"  # the days the person did something
    mine = {"weeks": None, "personal": None} if "personal" in failed else own
    return {
        "weeks": mine["weeks"],
        "personal": mine["personal"],
        "shared": None if "shared" in failed else together,
        "unavailable": list(failed),
    }


@router.get(
    "/me/story",
    dependencies=[Depends(require_bearer)],
    response_model=None,  # documented only, like /me/summary
    responses=responses(200, Story, "The last full week; never cached (`Cache-Control: no-store`)", UNAUTHORIZED),
    summary="The story of the last full week",
    description="What everyone did together from Monday to Sunday (UTC), and the caller's part in it. It switches "
    "to the next week on Monday at 01:00 UTC. No parameters: only the last week, and only the caller's own part.",
)
async def get_my_story(
    request: Request,
    response: Response,
    leaderboard: LeaderboardClient = Depends(get_leaderboard_client),
    names: ActivityNames = Depends(get_activity_names),
) -> dict[str, Any]:
    try:
        story = await leaderboard.get_json(request, "/community/me/story")
        activities = story["together"]["activities"] if story["together"] else []
        found = await names.lookup({str(activity["activity_id"]) for activity in activities})
        for activity in activities:
            names.add_names(activity, found)
        known = Story.model_validate(story).model_dump(mode="json")  # what isn't documented stays here
    except (ValueError, TypeError, KeyError) as exc:  # a 200, but not a story
        log.warning("Story not understood", extra={"error": type(exc).__name__})
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Upstream service error") from None
    response.headers["Cache-Control"] = "no-store"  # what the person did
    return known


EXPORT_FILENAME = "ecorise-export.json"


@router.get(
    "/me/export",
    dependencies=[Depends(require_bearer)],
    responses=responses(
        200,
        Export,
        "Everything, as an attachment (`ecorise-export.json`)",
        {**UNAUTHORIZED, 503: error("`export_unavailable`: a service couldn't answer; try again in a few minutes")},
        headers={
            "Content-Disposition": {
                "description": '`attachment; filename="ecorise-export.json"`',
                "schema": {"type": "string"},
            }
        },
    ),
    summary="Download everything EcoRise keeps about me (one JSON file)",
    description="`{exported_at, profile, activities, community}`, as an attachment. Complete or "
    "nothing: if any service can't answer, 503 `export_unavailable` (try again later).",
)
async def export_me(request: Request) -> JSONResponse:
    """Data export (GDPR): each service's own export, with the caller's token, in one document.

    The services are the entries of the shared personal-data registry (ADR 0012) that have an
    ``export_path``; each answer goes under its ``export_key``. Unlike /me/summary, never
    partial: a missing part would make it look like we keep less than we do. A 401 from any
    service (bad or expired token) is passed on as is.
    """

    services = [service for service in PERSONAL_DATA_SERVICES if service.export_path]
    parts = await asyncio.gather(
        *(personal_data_client(service).get_json(request, service.export_path) for service in services),
        return_exceptions=True,
    )
    names = [service.export_key for service in services]
    for result in parts:
        if isinstance(result, HTTPException) and result.status_code == status.HTTP_401_UNAUTHORIZED:
            raise result
    failed = {name: result for name, result in zip(names, parts) if isinstance(result, BaseException)}
    if failed:
        log.warning(
            "Export unavailable",
            extra={"parts": {name: getattr(exc, "status_code", type(exc).__name__) for name, exc in failed.items()}},
        )
        raise api_error(
            503, "export_unavailable", "We couldn't gather all your data just now. Please try again in a few minutes."
        )

    # Keys in the documented order (Export's fields), any others after them.
    order = list(Export.model_fields)
    answers = sorted(zip(names, parts), key=lambda item: order.index(item[0]) if item[0] in order else len(order))
    body = {"exported_at": datetime.now(UTC).isoformat(), **dict(answers)}
    return JSONResponse(body, headers={"Content-Disposition": f'attachment; filename="{EXPORT_FILENAME}"'})
