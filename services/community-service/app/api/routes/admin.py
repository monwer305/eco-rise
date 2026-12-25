from __future__ import annotations

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.errors import api_error

from app.core.security import GENERIC_AUTH_ERROR, require_super_admin
from app.db import get_session
from app.logging_config import get_logger
from app.schemas import GoalCreate, GoalOut, GoalUpdate, RecalculateResponse
from app.services.goals import GoalEnded, GoalOverlap, InvalidGoal, create_goal, goal_out, update_goal, view
from app.services.leaderboard import refresh_leaderboard_cache

router = APIRouter(tags=["admin"])
log = get_logger(__name__)


@router.post("/leaderboard/recalculate", response_model=RecalculateResponse)
async def recalculate(
    background_tasks: BackgroundTasks,
    _: dict = Depends(require_super_admin),
) -> RecalculateResponse:
    background_tasks.add_task(refresh_leaderboard_cache, snapshot=True)
    return RecalculateResponse()


def _admin_id(payload: dict) -> uuid.UUID:
    try:
        return uuid.UUID(str(payload.get("sub")))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR) from exc


_OVERLAP = (409, "goal_overlap", "Another community goal already covers part of this period")


@router.post("/community/goals", response_model=GoalOut, status_code=status.HTTP_201_CREATED)
async def create_community_goal(
    body: GoalCreate,
    payload: dict = Depends(require_super_admin),
    session: AsyncSession = Depends(get_session),
) -> GoalOut:
    """Set a community goal for everyone. Periods never overlap (409 `goal_overlap`)."""
    admin_id = _admin_id(payload)
    fields = body.model_dump()
    fields["metric"] = str(body.metric)
    try:
        goal = await create_goal(session, fields, admin_id)
    except InvalidGoal as exc:
        raise api_error(422, "validation_error", str(exc)) from exc
    except GoalOverlap as exc:
        raise api_error(*_OVERLAP) from exc
    await session.commit()
    log.info("Community goal created", extra={"goal_id": str(goal.id), "admin_id": str(admin_id)})
    return goal_out(await view(session, goal))


@router.patch("/community/goals/{goal_id}", response_model=GoalOut)
async def update_community_goal(
    goal_id: uuid.UUID,
    body: GoalUpdate,
    payload: dict = Depends(require_super_admin),
    session: AsyncSession = Depends(get_session),
) -> GoalOut:
    """Change some of a goal's fields; the result is validated like a new goal."""
    admin_id = _admin_id(payload)
    changes = body.model_dump(exclude_unset=True)
    if "metric" in changes:
        changes["metric"] = str(changes["metric"])
    try:
        goal = await update_goal(session, goal_id, changes)
    except GoalEnded as exc:
        raise api_error(409, "goal_ended", "This goal has ended: only its title can change") from exc
    except InvalidGoal as exc:
        raise api_error(422, "validation_error", str(exc)) from exc
    except GoalOverlap as exc:
        raise api_error(*_OVERLAP) from exc
    if goal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Community goal not found")
    await session.commit()
    log.info(
        "Community goal updated",
        extra={"goal_id": str(goal.id), "admin_id": str(admin_id), "fields": sorted(changes)},
    )
    return goal_out(await view(session, goal))
