"""Circles API (ADR 0013). Everything is behind CIRCLES_ENABLED."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.routing import APIRoute
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.routing import Match
from starlette.types import Scope

from eco_common.errors import api_error
from eco_common.pagination import Page, PageParams

from app.api.viewer import living_viewer, viewer_id
from app.circles import service
from app.circles.names import NamesUnavailable, names
from app.circles.schemas import CircleCreate, CircleOut
from app.config_utils import ConfigMapper
from app.core.security import get_token_payload
from app.db import get_session


class _FlaggedRoute(APIRoute):
    """Matches nothing while circles are off, so a request gets exactly what an unknown route
    gives: no 401, 405, 422 or redirect that would show the route exists."""

    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        return super().matches(scope) if ConfigMapper.get().CIRCLES_ENABLED else (Match.NONE, {})


router = APIRouter(tags=["circles"], route_class=_FlaggedRoute)


async def _require_name(user_id: uuid.UUID) -> None:
    """Members see each other's names, so nobody enters a circle without one."""
    try:
        found = await names([user_id])
    except NamesUnavailable as exc:
        raise api_error(503, "names_unavailable", "We couldn't check your name just now. Please try again") from exc
    if user_id not in found:
        raise api_error(409, "display_name_required", "Choose a display name first: members see each other's names")


@router.post("", response_model=CircleOut, status_code=status.HTTP_201_CREATED)
async def create_circle(
    body: CircleCreate,
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> CircleOut:
    """Start a circle, as its owner and only member."""
    if body.consent_version != service.CONSENT_VERSION:
        raise api_error(409, "consent_outdated", "The text you agreed to has changed. Please read it again")
    await _require_name(viewer_id(payload))  # a network call: before the lock, never under it
    viewer = await living_viewer(session, payload)
    try:
        circle_id = await service.create_circle(session, viewer, name=body.name, time_zone=body.time_zone)
    except service.TooManyOwned as exc:
        raise api_error(409, "too_many_owned_circles", f"You can own at most {service.MAX_OWNED} circles") from exc
    except service.TooManyCircles as exc:
        raise api_error(409, "too_many_circles", f"You can be in at most {service.MAX_CIRCLES} circles") from exc
    created = CircleOut.model_validate(await service.get_circle(session, circle_id, viewer))
    await session.commit()
    return created


@router.get("", response_model=Page[CircleOut])
async def my_circles(
    page: PageParams = Depends(),
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> Page[CircleOut]:
    """The circles the caller is in, in the order they joined."""
    rows, total = await service.list_circles(session, viewer_id(payload), page.limit, page.offset)
    return Page.of([CircleOut.model_validate(row) for row in rows], total, page)


@router.get("/{circle_id}", response_model=CircleOut)
async def one_circle(
    circle_id: uuid.UUID,
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> CircleOut:
    """A circle the caller is in; the same 404 for one they aren't in and one that doesn't exist."""
    found = await service.get_circle(session, circle_id, viewer_id(payload))
    if found is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Circle not found")
    return CircleOut.model_validate(found)
