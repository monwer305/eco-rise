from __future__ import annotations

import hmac
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config_utils import ConfigMapper
from app.core.security import GENERIC_AUTH_ERROR
from app.db import get_session
from app.schemas import ScoreUpdateRequest, ScoreUpdateResponse
from app.logging_config import get_logger
from app.services.leaderboard import invalidate_leaderboard_cache, record_score_event
from app.services.user_data import delete_user_data

router = APIRouter(tags=["internal"])
log = get_logger(__name__)


def _require_internal_secret(request: Request) -> None:
    settings = ConfigMapper.get()
    secret = request.headers.get("X-Internal-Secret", "")
    if not settings.INTERNAL_SECRET or not hmac.compare_digest(secret, settings.INTERNAL_SECRET):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR)


@router.post(
    "/leaderboard/update",
    response_model=ScoreUpdateResponse,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "Duplicate event_id; already applied, nothing changed"}},
)
async def update_leaderboard(
    payload: ScoreUpdateRequest,
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
) -> ScoreUpdateResponse:
    _require_internal_secret(request)

    result = await record_score_event(
        session,
        event_id=payload.event_id,
        user_id=payload.user_id,
        points=payload.points,
        occurred_at=payload.occurred_at,
        source=payload.source,
        activity_id=payload.activity_id,
        impact=payload.impact,
    )

    if result.applied:
        # Runs after the response (and after get_session commits).
        background_tasks.add_task(invalidate_leaderboard_cache)
    else:
        response.status_code = status.HTTP_200_OK

    return ScoreUpdateResponse(
        user_id=result.user_id,
        new_total_points=result.total_points,
        new_monthly_points=result.monthly_points,
        last_updated=result.last_updated,
        applied=result.applied,
    )


@router.delete(
    "/users/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(_require_internal_secret)],
)
async def delete_user(
    user_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Delete a deleted account's data here (ADR 0007; called by auth-service's outbox).

    Score and cheers are deleted; in score events, the shared counters and snapshots the person
    is replaced by a random stand-in, so "N people did this" stays true and event ids still
    dedupe; totals are untouched; they leave their circles, and the longest-standing member of
    one they owned becomes its owner (empty: closed); later events for the id are ignored (tombstone). Idempotent.
    """
    deleted = await delete_user_data(session, user_id)
    # After the response (and after get_session commits): the boards must not show them again.
    background_tasks.add_task(invalidate_leaderboard_cache)
    log.info(
        "Deleted a deleted account's data",
        extra={
            "user_id": str(user_id),
            "cheers": deleted.cheers,
            "score_events_unlinked": deleted.score_events_unlinked,
            "days_unlinked": deleted.days_unlinked,
            "snapshots_unlinked": deleted.snapshots_unlinked,
            "circles": deleted.circles,
        },
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
