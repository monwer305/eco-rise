"""Community goal: one shared target for everyone over a period (docs/product.md: "together
before against"). Progress comes from the shared counters on read (community.metric_total)."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CommunityGoal, utcnow
from app.schemas import GoalOut
from app.services.community import metric_total
from app.services.small_groups import min_people

GRACE_DAYS = 3  # an ended goal stays on show this many days after ends_on
MAX_DAYS = 366  # longest goal, both ends counted
EXCLUSION_VIOLATION = "23P01"
CHECK_VIOLATION = "23514"
DEADLOCK = "40P01"  # opposing changes waiting on each other's ranges: one of them overlaps


class GoalOverlap(ValueError):
    """Another goal already covers part of the period."""


class InvalidGoal(ValueError):
    pass


class GoalEnded(ValueError):
    """An ended goal's metric, target and dates are history: only its title may change."""


@dataclass
class GoalView:
    goal: CommunityGoal
    progress: float  # as it may be shown: 0, or the target once reached, unless progress_shown
    state: str  # in_progress | reached | ended; always from the real progress
    progress_shown: bool


def check_period(starts_on: dt.date, ends_on: dt.date) -> None:
    if ends_on < starts_on:
        raise InvalidGoal("ends_on can't be before starts_on")
    if (ends_on - starts_on).days >= MAX_DAYS:
        raise InvalidGoal(f"A goal lasts at most {MAX_DAYS} days")


async def view(session: AsyncSession, goal: CommunityGoal, today: dt.date | None = None) -> GoalView:
    today = today or utcnow().date()
    progress, people = await metric_total(session, goal.metric, goal.starts_on, goal.ends_on)
    if progress >= float(goal.target):
        state = "reached"
    elif goal.ends_on < today:
        state = "ended"
    else:
        state = "in_progress"
    shown = people >= min_people()
    if not shown:
        progress = float(goal.target) if state == "reached" else 0.0
    return GoalView(goal, progress, state, shown)


async def current_goal(session: AsyncSession, today: dt.date | None = None) -> GoalView | None:
    """Today's goal; else the latest one that ended in the last GRACE_DAYS days; else None.
    Periods never overlap, so the first goal ending on or after the grace start that has
    started is the one."""
    today = today or utcnow().date()
    goal = await session.scalar(
        select(CommunityGoal)
        .where(
            CommunityGoal.starts_on <= today,
            CommunityGoal.ends_on >= today - dt.timedelta(days=GRACE_DAYS),
        )
        .order_by(desc(CommunityGoal.ends_on))
        .limit(1)
    )
    return None if goal is None else await view(session, goal, today)


async def _flush(session: AsyncSession) -> None:
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        code = getattr(exc.orig, "sqlstate", None)
        if code == EXCLUSION_VIOLATION:
            raise GoalOverlap() from exc
        if code == CHECK_VIOLATION:
            raise InvalidGoal("The goal's values are out of range") from exc
        raise
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) != DEADLOCK:
            raise
        await session.rollback()
        raise GoalOverlap() from exc


async def create_goal(session: AsyncSession, fields: dict[str, Any], admin_id: UUID) -> CommunityGoal:
    check_period(fields["starts_on"], fields["ends_on"])
    goal = CommunityGoal(**fields, created_by=admin_id)
    session.add(goal)
    await _flush(session)
    return goal


async def update_goal(session: AsyncSession, goal_id: UUID, changes: dict[str, Any]) -> CommunityGoal | None:
    goal = await session.get(CommunityGoal, goal_id, with_for_update=True)
    if goal is None:
        return None
    if goal.ends_on < utcnow().date() and any(
        getattr(goal, key) != value for key, value in changes.items() if key != "title"
    ):
        raise GoalEnded(str(goal_id))
    check_period(changes.get("starts_on", goal.starts_on), changes.get("ends_on", goal.ends_on))
    for key, value in changes.items():
        setattr(goal, key, value)
    goal.updated_at = utcnow()
    await _flush(session)
    return goal


def goal_out(found: GoalView) -> GoalOut:
    goal = found.goal
    return GoalOut(
        id=goal.id, title=goal.title, metric=goal.metric, target=float(goal.target),
        starts_on=goal.starts_on, ends_on=goal.ends_on, progress=found.progress, state=found.state,
        progress_shown=found.progress_shown,
    )
