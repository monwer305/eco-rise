"""Removing and blocking people (ADR 0013). The other circle routes: ``routes.py``."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.errors import api_error
from eco_common.pagination import Page, PageParams

from app.api.viewer import living_viewer, viewer_id
from app.circles import moderation
from app.circles.membership import get_role, lock_and_get_role
from app.circles.names import NamesUnavailable, names
from app.circles.routes import lock_as_owner, not_found, require_owner
from app.circles.schemas import BlockOut, RemovalOut
from app.core.security import get_token_payload
from app.db import get_session

router = APIRouter(tags=["circles"])


def _gone() -> Response:
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _no_such_member() -> HTTPException:
    return api_error(404, "member_not_found", "That person isn't in this circle any more")


async def _name_seen(session: AsyncSession, viewer: uuid.UUID, person: uuid.UUID) -> str | None:
    """The name the viewer sees now, or None. A network call: before any lock, never under one."""
    hidden = await moderation.hidden_from(session, viewer, [person])
    await session.commit()  # no connection held meanwhile
    if hidden:
        return None
    try:
        return (await names([person])).get(person)
    except NamesUnavailable:
        return None  # the removal or block matters more than the name in a list


async def target_member(session: AsyncSession, circle_id: uuid.UUID, viewer: uuid.UUID, member_id: uuid.UUID) -> uuid.UUID:
    person = await moderation.find_member(session, circle_id, member_id)
    if person is None:
        raise _no_such_member()
    if person == viewer:
        raise api_error(409, "not_yourself", "You can't do this to yourself")
    return person


@router.delete("/circles/{circle_id}/members/{member_id}", status_code=204, response_class=Response)
async def remove_member(
    circle_id: uuid.UUID,
    member_id: uuid.UUID,
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Take someone out, for the owner. They can't join again until the owner lifts it."""
    viewer = viewer_id(payload)
    require_owner(await get_role(session, circle_id, viewer))
    name = await _name_seen(session, viewer, await target_member(session, circle_id, viewer, member_id))
    await lock_as_owner(session, circle_id, payload)
    person = await target_member(session, circle_id, viewer, member_id)  # they may have left meanwhile
    await moderation.remove_member(session, circle_id, person, name)
    await session.commit()
    return _gone()


@router.get("/circles/{circle_id}/removals", response_model=Page[RemovalOut])
async def list_removals(
    circle_id: uuid.UUID,
    page: PageParams = Depends(),
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> Page[RemovalOut]:
    """Who was removed, for the owner, newest first."""
    require_owner(await get_role(session, circle_id, viewer_id(payload)))
    rows, total = await moderation.list_removals(session, circle_id, page.limit, page.offset)
    return Page.of([RemovalOut.model_validate(row) for row in rows], total, page)


@router.delete("/circles/{circle_id}/removals/{removal_id}", status_code=204, response_class=Response)
async def lift_removal(
    circle_id: uuid.UUID,
    removal_id: uuid.UUID,
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Let someone join again (with an invite), for the owner."""
    await lock_as_owner(session, circle_id, payload)
    if not await moderation.lift_removal(session, circle_id, removal_id):
        raise api_error(404, "removal_not_found", "There's no such removal in this circle")
    await session.commit()
    return _gone()


@router.post("/circles/{circle_id}/members/{member_id}/block", status_code=204, response_class=Response)
async def block_member(
    circle_id: uuid.UUID,
    member_id: uuid.UUID,
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Stop seeing each other's names, in every circle. Nobody leaves; again is a no-op."""
    viewer = viewer_id(payload)
    if await get_role(session, circle_id, viewer) is None:
        raise not_found()
    name = await _name_seen(session, viewer, await target_member(session, circle_id, viewer, member_id))
    await living_viewer(session, payload)
    if await lock_and_get_role(session, circle_id, viewer) is None:
        raise not_found()
    person = await target_member(session, circle_id, viewer, member_id)  # they may have left meanwhile
    await moderation.block(session, viewer, person, name)
    await session.commit()
    return _gone()


@router.get("/blocks", response_model=Page[BlockOut])
async def list_blocks(
    page: PageParams = Depends(),
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> Page[BlockOut]:
    """People the caller blocked, newest first. Nobody is told who blocked them."""
    rows, total = await moderation.list_blocks(session, viewer_id(payload), page.limit, page.offset)
    return Page.of([BlockOut.model_validate(row) for row in rows], total, page)


@router.delete("/blocks/{block_id}", status_code=204, response_class=Response)
async def unblock(
    block_id: uuid.UUID,
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> Response:
    if not await moderation.unblock(session, await living_viewer(session, payload), block_id):
        raise api_error(404, "block_not_found", "There's no such block")
    await session.commit()
    return _gone()
