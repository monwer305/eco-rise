"""The caller's favourite activities (``/activities/my/favourites``; the gateway's /v1/me/favourites)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.errors import api_error

from app.api.deps import get_session
from app.api.routes.submissions import _parse_user_uuid
from app.core.security import AuthenticatedUser, get_current_user
from app.logging_config import get_logger
from app.models.activity import Activity
from app.models.base import utcnow
from app.models.favourite_activity import FavouriteActivity
from app.schemas.activity import ActivityOut
from app.schemas.favourite import MAX_FAVOURITES, Favourites, FavouritesUpdate
from app.services.limits import lock_live_user

router = APIRouter(prefix="/my/favourites", tags=["favourites"])
log = get_logger(__name__)

UNKNOWN_ACTIVITY_CODE = "unknown_activity"
UNKNOWN_ACTIVITY_MESSAGE = "One of these activities can't be a favourite. Pick from the activities listed now."


async def _favourites(session: AsyncSession, user_id: UUID) -> Favourites:
    """The person's favourites in their order, only activities that are listed (active) now."""
    rows = await session.scalars(
        select(Activity)
        .join(FavouriteActivity, FavouriteActivity.activity_id == Activity.id)
        .where(FavouriteActivity.user_id == user_id, Activity.is_active.is_(True))
        .order_by(FavouriteActivity.position)
    )
    return Favourites(items=[ActivityOut.model_validate(a, from_attributes=True) for a in rows])


@router.get("", response_model=Favourites)
async def get_my_favourites(
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Favourites:
    """Inactive activities are left out but kept: they're back once reactivated."""
    return await _favourites(session, _parse_user_uuid(current_user))


@router.put("", response_model=Favourites)
async def put_my_favourites(
    payload: FavouritesUpdate,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Favourites:
    """Replace the whole list (at most 12, no duplicates; 422). Every id must be an activity
    listed now, else 422 ``unknown_activity`` (the same for a missing and an inactive one).
    Hidden favourites (inactive activities) are kept after it while there's room for them."""
    user_id = _parse_user_uuid(current_user)
    ids = payload.activity_ids
    # Two PUTs at once would both delete, then collide inserting; the account deletion takes
    # the same lock, so it never runs in the middle of one either; a PUT reaching it after the
    # deletion is refused (tombstone).
    await lock_live_user(session, user_id)
    if ids:
        # FOR SHARE: an activity checked here can't be deleted or deactivated until we commit.
        listed = set(
            await session.scalars(
                select(Activity.id).where(Activity.id.in_(ids), Activity.is_active.is_(True)).with_for_update(read=True)
            )
        )
        if len(listed) != len(ids):
            raise api_error(status.HTTP_422_UNPROCESSABLE_ENTITY, UNKNOWN_ACTIVITY_CODE, UNKNOWN_ACTIVITY_MESSAGE)

    mine = FavouriteActivity.user_id == user_id
    previous = (
        await session.execute(
            select(FavouriteActivity.activity_id, FavouriteActivity.created_at, Activity.is_active)
            .join(Activity, Activity.id == FavouriteActivity.activity_id)
            .where(mine)
            .order_by(FavouriteActivity.position)
        )
    ).all()
    # An activity that stays a favourite keeps the day it became one (the export shows it).
    since = {activity_id: created_at for activity_id, created_at, _ in previous}
    # Favourites whose activity is inactive are hidden, so the caller can neither see nor send
    # them: they stay, after the new list, as long as the total stays within the limit, and are
    # back once the activity is reactivated.
    hidden = [a for a, _, active in previous if not active and a not in set(ids)]
    keep = list(ids) + hidden[: MAX_FAVOURITES - len(ids)]
    await session.execute(delete(FavouriteActivity).where(mine))
    now = utcnow()
    session.add_all(
        FavouriteActivity(user_id=user_id, activity_id=activity_id, position=position, created_at=since.get(activity_id, now))
        for position, activity_id in enumerate(keep)
    )
    await session.flush()
    log.info("Favourites replaced", extra={"user_id": str(user_id), "stored": len(keep), "sent": len(ids)})
    return await _favourites(session, user_id)
