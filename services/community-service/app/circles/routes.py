"""Circles API (ADR 0013). Added to the app only when CIRCLES_ENABLED is on (app/main.py)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.errors import api_error
from eco_common.idempotency import IDEMPOTENCY_HEADER, REPLAYED_HEADER, parse_idempotency_key
from eco_common.pagination import Page, PageParams

from app.api.viewer import living_viewer, viewer_id
from app.circles import invites, limits, membership, reports, service
from app.circles.membership import end_invite, get_role, lock_and_get_role
from app.circles.models import CircleRole
from app.circles.moderation import hidden_from
from app.circles.names import NamesUnavailable, names
from app.circles.numbers import get_circle_with_numbers
from app.circles.schemas import (
    CircleCreate, CircleDetail, CircleOut, CirclePage, CircleRename, InviteOut, InvitePreview, InvitePreviewRequest,
    JoinRequest, LeaveRequest, MemberOut, PairTotalsRequest, ReportableOut,
)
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


def not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Circle not found")


def _no_such_invite() -> HTTPException:
    """One answer for every code that doesn't work."""
    return api_error(404, "invite_not_found", "This invite doesn't work. Ask for a new one")


def _too_many_circles() -> HTTPException:
    return api_error(409, "too_many_circles", f"You can be in at most {service.MAX_CIRCLES} circles")


def require_owner(role: str | None) -> None:
    if role is None:
        raise not_found()
    if role != CircleRole.OWNER:
        raise api_error(403, "owner_only", "Only the circle's owner can do this")


async def lock_as_owner(session: AsyncSession, circle_id: uuid.UUID, payload: dict) -> uuid.UUID:
    """The person's lock, then the circle's, for something only its owner may do; returns the person."""
    viewer = await living_viewer(session, payload)
    role = await get_role(session, circle_id, viewer)
    if role == CircleRole.OWNER:  # anyone else is refused without waiting for, or holding up, the circle
        role = await lock_and_get_role(session, circle_id, viewer)
    require_owner(role)
    return viewer


async def _limited_payload(payload: dict = Depends(get_token_payload)) -> dict:
    await limits.codes.check(viewer_id(payload))
    return payload


@router.post(
    "",
    response_model=CircleOut,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "Already started with this key; nothing changed", "model": CircleOut}},
)
async def create_circle(
    body: CircleCreate,
    response: Response,
    idempotency_key: str | None = Header(
        default=None, alias=IDEMPOTENCY_HEADER, description="A retry with the same key returns the circle it started"
    ),
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> CircleOut:
    """Start a circle, as its owner and only member."""
    key = parse_idempotency_key(idempotency_key)
    _require_consent(body.consent_version)
    await _require_name(viewer_id(payload))  # a network call: before the lock, never under it
    viewer = await living_viewer(session, payload)
    try:
        if key is not None:  # before the limits: the circle it started may be what filled them
            started = await service.find_started(session, viewer, key, name=body.name, time_zone=body.time_zone)
            if started is not None:
                response.status_code = status.HTTP_200_OK
                response.headers[REPLAYED_HEADER] = "true"
                return CircleOut.model_validate(started)
        circle_id = await service.create_circle(session, viewer, name=body.name, time_zone=body.time_zone, key=key)
    except service.KeyReused as exc:
        raise api_error(
            409, "idempotency_key_reused", f"This {IDEMPOTENCY_HEADER} was already used to start a circle; use a new key"
        ) from exc
    except service.TooManyOwned as exc:
        raise api_error(409, "too_many_owned_circles", f"You can own at most {service.MAX_OWNED} circles") from exc
    except service.TooManyCircles as exc:
        raise _too_many_circles() from exc
    created = CircleOut.model_validate(await service.get_circle(session, circle_id, viewer))
    await session.commit()
    return created


@router.get("", response_model=CirclePage)
async def my_circles(
    page: PageParams = Depends(),
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> CirclePage:
    """The circles the caller is in, in the order they joined, and the consent version to start one."""
    rows, total = await service.list_circles(session, viewer_id(payload), page.limit, page.offset)
    return CirclePage(
        items=[CircleOut.model_validate(row) for row in rows], total=total, limit=page.limit, offset=page.offset,
        consent_version=service.CONSENT_VERSION,
    )


@router.get("/reportable", response_model=Page[ReportableOut])  # before /{circle_id}, which would match it
async def reportable_circles(
    response: Response,
    page: PageParams = Depends(),
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> Page[ReportableOut]:
    """Circles whose owner removed the caller in the last 30 days, the latest first: they can still
    report them (POST /circles/{circle_id}/reports)."""
    response.headers["Cache-Control"] = "no-store"
    rows, total = await reports.list_reportable(session, viewer_id(payload), page.limit, page.offset)
    items = [
        ReportableOut(circle_id=row.circle_id, name=row.circle_name, report_until=row.removed_at + reports.AFTER_REMOVAL)
        for row in rows
    ]
    return Page.of(items, total, page)


@router.get("/{circle_id}", response_model=CircleDetail)
async def one_circle(
    circle_id: uuid.UUID,
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> CircleDetail:
    """A circle the caller is in, with its numbers; the same 404 for one they aren't in and one
    that doesn't exist."""
    found = await get_circle_with_numbers(session, circle_id, viewer_id(payload))
    if found is None:
        raise not_found()
    return found


@router.patch("/{circle_id}", response_model=CircleOut)
async def rename_circle(
    circle_id: uuid.UUID,
    body: CircleRename,
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> CircleOut:
    """Rename the circle, for its owner: also how a new owner drops a name that was about the last one."""
    viewer = await lock_as_owner(session, circle_id, payload)
    await service.rename_circle(session, circle_id, body.name)
    renamed = CircleOut.model_validate(await service.get_circle(session, circle_id, viewer))
    await session.commit()
    return renamed


@router.delete("/{circle_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def close_circle(
    circle_id: uuid.UUID,
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Close the circle for everyone, for its owner."""
    await lock_as_owner(session, circle_id, payload)
    await service.close_circle(session, circle_id)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{circle_id}/members", response_model=Page[MemberOut])
async def circle_members(
    circle_id: uuid.UUID,
    page: PageParams = Depends(),
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> Page[MemberOut]:
    """Who is in the circle, longest-standing first. Without auth-service, everyone's name is null."""
    viewer = viewer_id(payload)
    circle = await service.get_circle(session, circle_id, viewer)
    if circle is None:
        raise not_found()
    rows = await service.list_members(session, circle_id, page.limit, page.offset)
    hidden = await hidden_from(session, viewer, [row.user_id for row in rows])
    await session.commit()  # no connection held during the network call
    try:
        known = await names(row.user_id for row in rows)
    except NamesUnavailable:
        known = {}
    # Hidden here, not in names(): its cache is everyone's.
    known = {person: name for person, name in known.items() if person not in hidden}
    items = [
        MemberOut(id=row.id, name=known.get(row.user_id), role=row.role, is_me=row.user_id == viewer) for row in rows
    ]
    return Page.of(items, circle.member_count, page)


@router.post("/{circle_id}/leave", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def leave_circle(
    circle_id: uuid.UUID,
    body: LeaveRequest | None = None,
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Leave, and report the circle or a member while at it. An owner names who takes over; an
    owner who is alone closes the circle."""
    report = body.report if body else None
    if report:  # before the lock: it may ask Redis
        await limits.reports.check(viewer_id(payload))
    viewer = await living_viewer(session, payload)
    if report and not await reports.report_as_member(session, circle_id, viewer, report.reason, report.member_id):
        raise not_found()
    try:
        await membership.leave(session, circle_id, viewer, body.successor_id if body else None)
    except membership.NotAMember as exc:
        raise not_found() from exc
    except membership.SuccessorRequired as exc:
        raise api_error(409, "successor_required", "Choose who takes over the circle first") from exc
    except membership.NoSuchSuccessor as exc:
        raise api_error(404, "successor_not_found", "That person isn't in this circle any more") from exc
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/{circle_id}/pair-totals", response_model=CircleOut)
async def show_pair_totals(
    circle_id: uuid.UUID,
    body: PairTotalsRequest,
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> CircleOut:
    """In a circle of two: agree to show its numbers, or withdraw. They show once both agreed. The
    answer is the same whatever the other person chose."""
    viewer = await living_viewer(session, payload)
    try:
        await membership.show_pair_totals(session, circle_id, viewer, body.show, body.other_member_id)
    except membership.NotAMember as exc:
        raise not_found() from exc
    except membership.PairChanged as exc:
        raise api_error(409, "pair_changed", "The people in this circle have changed. Take another look first") from exc
    except membership.NotAPair as exc:
        raise api_error(409, "not_a_pair", "Only a circle of two people needs this") from exc
    circle = CircleOut.model_validate(await service.get_circle(session, circle_id, viewer))
    await session.commit()
    return circle


@router.put("/{circle_id}/invite", response_model=InviteOut)
async def replace_invite(
    circle_id: uuid.UUID,
    response: Response,
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> InviteOut:
    """A new invite code, for the owner; the one before stops working."""
    await lock_as_owner(session, circle_id, payload)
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
    await lock_as_owner(session, circle_id, payload)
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
    hidden = await hidden_from(session, viewer, [found.owner_id])  # only for someone in it already
    await session.commit()  # no lock or connection held during the network call
    try:
        owner = await names([found.owner_id])
    except NamesUnavailable as exc:
        raise api_error(503, "names_unavailable", "We couldn't load this invite just now. Please try again") from exc
    return InvitePreview(
        name=found.name, member_count=found.member_count, owner_name=None if hidden else owner.get(found.owner_id),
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
