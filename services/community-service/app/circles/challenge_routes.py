"""Creating and cancelling shared challenges (ADR 0013). The other circle routes: ``routes.py``."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.errors import api_error

from app.api.viewer import viewer_id
from app.circles import challenges, limits
from app.circles.activities import ActivitiesUnavailable, find
from app.circles.membership import get_role
from app.circles.routes import lock_as_owner, require_owner
from app.circles.schemas import ChallengeCreate, ChallengeOut
from app.core.security import get_token_payload
from app.db import get_session

router = APIRouter(prefix="/circles/{circle_id}/challenges", tags=["circles"])


@router.post("", response_model=ChallengeOut, status_code=status.HTTP_201_CREATED)
async def create_challenge(
    circle_id: uuid.UUID,
    body: ChallengeCreate,
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> ChallengeOut:
    """Start a challenge at the circle's next midnight, for its owner."""
    await limits.challenges.check(viewer_id(payload))  # before the locks, and the call to activity-service
    require_owner(await get_role(session, circle_id, viewer_id(payload)))
    await session.commit()  # no lock or connection held during the network call
    try:
        activity = await find(body.activity_id)
    except ActivitiesUnavailable as exc:
        raise api_error(503, "activities_unavailable", "We couldn't check the activity. Please try again") from exc
    if activity is None:
        raise api_error(422, "activity_unavailable", "This activity isn't available any more. Choose another one")
    await lock_as_owner(session, circle_id, payload)  # asked again: the circle may have a new owner
    try:
        created = await challenges.create(
            session, circle_id, activity_id=body.activity_id, activity=activity, target=body.target, days=body.days
        )
    except challenges.ChallengeRunning as exc:
        raise api_error(409, "challenge_running", "This circle already has a challenge. Finish or cancel it first") from exc
    await session.commit()
    return created


@router.delete("/{challenge_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def cancel_challenge(
    circle_id: uuid.UUID,
    challenge_id: uuid.UUID,
    payload: dict = Depends(get_token_payload),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Call the challenge off, for the circle's owner."""
    await lock_as_owner(session, circle_id, payload)
    if not await challenges.cancel(session, circle_id, challenge_id):
        raise api_error(404, "challenge_not_found", "There's no such challenge to cancel in this circle")
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
