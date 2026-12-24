"""Service-to-service endpoints (never exposed by the gateway). Require X-Internal-Secret."""

from __future__ import annotations

import hmac
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.config_utils import ConfigMapper
from app.core.security import GENERIC_AUTH_ERROR
from app.logging_config import get_logger
from app.models.award_outbox import AwardOutbox
from app.models.base import utcnow
from app.models.deleted_user import DeletedUser
from app.models.favourite_activity import FavouriteActivity
from app.models.user_activity import UserActivity
from app.services.limits import lock_user_logs

router = APIRouter(prefix="/internal", tags=["internal"])
log = get_logger(__name__)


def require_internal_secret(request: Request) -> None:
    expected = ConfigMapper.get().INTERNAL_SECRET
    given = request.headers.get("X-Internal-Secret", "")
    # Unset secret: always refused, never open.
    if not expected or not hmac.compare_digest(given, expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR)


@router.delete(
    "/users/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(require_internal_secret)],
)
async def delete_user_data(user_id: UUID, session: AsyncSession = Depends(get_session)) -> Response:
    """Delete everything this service keeps about a deleted account (ADR 0007).

    Called by auth-service's deletion outbox. Every submission of theirs goes, with any award
    still waiting to be sent (so nothing about them reaches the leaderboard afterwards), and their
    favourites. A tombstone (``deleted_users``) refuses anything logged or saved for the id later.
    Idempotent: 204 also when there is nothing (left) to delete.
    """
    await lock_user_logs(session, user_id)  # waits for a log of theirs that is being saved
    # The tombstone: a log or favourites change reaching the lock after us is refused.
    await session.execute(pg_insert(DeletedUser).values(user_id=user_id, deleted_at=utcnow()).on_conflict_do_nothing())
    awards = await session.execute(delete(AwardOutbox).where(AwardOutbox.user_id == user_id))
    logs = await session.execute(delete(UserActivity).where(UserActivity.user_id == user_id))
    favourites = await session.execute(delete(FavouriteActivity).where(FavouriteActivity.user_id == user_id))
    log.info(
        "Deleted a deleted account's data",
        extra={
            "user_id": str(user_id),
            "submissions": logs.rowcount,
            "pending_awards": awards.rowcount,
            "favourites": favourites.rowcount,
        },
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
