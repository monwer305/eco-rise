"""Circles API (ADR 0013). Added to the app only when CIRCLES_ENABLED is on (app/main.py)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.errors import api_error
from eco_common.pagination import Page, PageParams

from app.api.viewer import living_viewer, viewer_id
from app.circles import invites, service
from app.circles.limits import limit_codes
from app.circles.membership import end_invite, get_role, lock_and_get_role
from app.circles.models import CircleRole
from app.circles.names import NamesUnavailable, names
from app.circles.schemas import CircleCreate, CircleOut, InviteOut, InvitePreview, InvitePreviewRequest, JoinRequest
from app.core.security import get_token_payload
from app.db import get_session


router = APIRouter(tags=["circles"])


async def _require_name(user_id: uuid.UUID) -> None:
    """Members see each other's names, so nobody enters a circle without one."""
    try:
        found = await names([user_id])
    except NamesUnavailable as exc:
        raise api_error(503, "names_unavailable", "We couldn't check your name just now. Please try again") from exc
    if user_id not in found:
        raise api_error(409, "display_name_required", "Choose a display name first: members see each other's names")


def _require_consent(version: int) -> None:
    if version != service.CONSENT_VERSION:
        raise api_error(409, "consent_outdated", "The text you agreed to has changed. Please read it again")


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Circle not found")


def _no_such_invite() -> HTTPException:
    """One answer for every code that doesn't work."""
    return api_error(404, "invite_not_found", "This invite doesn't work. Ask for a new one")


def _too_many_circles() -> HTTPException:
    return api_error(409, "too_many_circles", f"You can be in at most {service.MAX_CIRCLES} circles")


async def _lock_as_owner(session: AsyncSession, circle_id: uuid.UUID, payload: dict) -> None:
    """The person's lock, then the circle's, for something only its owner may do."""
    viewer = await living_viewer(session, payload)
    role = await get_role(session, circle_id, viewer)
    if role == CircleRole.OWNER:  # anyone else is refused without waiting for, or holding up, the circle
        role = await lock_and_get_role(session, circle_id, viewer)
    if role is None:
        raise _not_found()
    if role != CircleRole.OWNER:
        raise api_error(403, "owner_only", "Only the circle's owner can do this")


async def _limited_payload(payload: dict = Depends(get_token_payload)) -> dict:
    await limit_codes(viewer_id(payload))
    return payload


@router.post("", response_model=CircleOut, status_code=status.HTTP_201_CREATED)
async def create_circle(
    body: CircleCreate,
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> CircleOut:
    """Start a circle, as its owner and only member."""
    _require_consent(body.consent_version)
    await _require_name(viewer_id(payload))  # a network call: before the lock, never under it
    viewer = await living_viewer(session, payload)
    try:
        circle_id = await service.create_circle(session, viewer, name=body.name, time_zone=body.time_zone)
    except service.TooManyOwned as exc:
        raise api_error(409, "too_many_owned_circles", f"You can own at most {service.MAX_OWNED} circles") from exc
    except service.TooManyCircles as exc:
        raise _too_many_circles() from exc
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
        raise _not_found()
    return CircleOut.model_validate(found)


@router.put("/{circle_id}/invite", response_model=InviteOut)
async def replace_invite(
    circle_id: uuid.UUID,
    response: Response,
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> InviteOut:
    """A new invite code, for the owner; the one before stops working."""
    await _lock_as_owner(session, circle_id, payload)
    code, expires_at = await invites.replace_invite(session, circle_id)
    await session.commit()
    response.headers["Cache-Control"] = "no-store"
    return InviteOut(code=code, expires_at=expires_at)


@router.delete("/{circle_id}/invite", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def revoke_invite(
    circle_id: uuid.UUID,
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """End the invite, if there is one."""
    await _lock_as_owner(session, circle_id, payload)
    await end_invite(session, circle_id)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/invites/preview", response_model=InvitePreview)
async def preview_invite(
    body: InvitePreviewRequest,
    payload: dict = Depends(_limited_payload),
    session: AsyncSession = Depends(get_session),
) -> InvitePreview:
    """Whose circle a code opens, before agreeing to join it."""
    viewer = await living_viewer(session, payload)
    try:
        found = await invites.preview(session, invites.code_hash(body.code), viewer)
    except invites.NoSuchInvite as exc:
        raise _no_such_invite() from exc
    await session.commit()  # no lock or connection held during the network call
    try:
        owner = await names([found.owner_id])
    except NamesUnavailable as exc:
        raise api_error(503, "names_unavailable", "We couldn't load this invite just now. Please try again") from exc
    return InvitePreview(
        name=found.name, member_count=found.member_count, owner_name=owner.get(found.owner_id),
        consent_version=service.CONSENT_VERSION, already_member=found.already_member,
    )


@router.post(
    "/join",
    response_model=CircleOut,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "Already a member; nothing changed", "model": CircleOut}},
)
async def join_circle(
    body: JoinRequest,
    response: Response,
    payload: dict = Depends(_limited_payload),
    session: AsyncSession = Depends(get_session),
) -> CircleOut:
    """Join the circle a code opens."""
    _require_consent(body.consent_version)
    await _require_name(viewer_id(payload))  # before the lock, as in create_circle
    viewer = await living_viewer(session, payload)
    try:
        circle_id, joined = await invites.join(session, invites.code_hash(body.code), viewer)
    except invites.NoSuchInvite as exc:
        raise _no_such_invite() from exc
    except service.TooManyCircles as exc:
        raise _too_many_circles() from exc
    except invites.CircleFull as exc:
        raise api_error(409, "circle_full", f"A circle can have at most {invites.MAX_MEMBERS} members") from exc
    circle = CircleOut.model_validate(await service.get_circle(session, circle_id, viewer))
    await session.commit()
    if not joined:
        response.status_code = status.HTTP_200_OK
    return circle
