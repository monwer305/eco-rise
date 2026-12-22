"""One person's data here: export it, or delete it when their account is deleted (ADR 0007).

Deletion removes their score, their score events and their cheers. The shared counters stay
true: in ``activity_daily_people`` their id is replaced by one new random id (the same one on
every row, so "N different people this month" still counts them once), which links to nobody;
``activity_daily_totals`` hold no person and are left as they are.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ActivityDailyCheer, ActivityDailyPerson, ScoreEvent, UserScore


@dataclass
class DeletedUserData:
    scores: int
    score_events: int
    cheers: int
    days_pseudonymised: int


async def export_user_data(session: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    score = await session.get(UserScore, user_id)
    events = (
        await session.scalars(
            select(ScoreEvent)
            .where(ScoreEvent.user_id == user_id)
            .order_by(ScoreEvent.occurred_at, ScoreEvent.event_id)
        )
    ).all()
    days = (
        await session.scalars(
            select(ActivityDailyPerson)
            .where(ActivityDailyPerson.user_id == user_id)
            .order_by(ActivityDailyPerson.day, ActivityDailyPerson.activity_id)
        )
    ).all()
    cheers = (
        await session.scalars(
            select(ActivityDailyCheer)
            .where(ActivityDailyCheer.user_id == user_id)
            .order_by(ActivityDailyCheer.day, ActivityDailyCheer.activity_id)
        )
    ).all()
    return {
        "user_id": user_id,
        "score": score,
        "score_events": list(events),
        "counted_in": list(days),
        "cheers": list(cheers),
    }


async def delete_user_data(session: AsyncSession, user_id: uuid.UUID) -> DeletedUserData:
    """Delete or unlink everything about the person (the caller commits). Safe to repeat."""
    scores = await session.execute(delete(UserScore).where(UserScore.user_id == user_id))
    events = await session.execute(delete(ScoreEvent).where(ScoreEvent.user_id == user_id))
    cheers = await session.execute(delete(ActivityDailyCheer).where(ActivityDailyCheer.user_id == user_id))
    stand_in = uuid.uuid4()  # new for every deleted account, stored nowhere else
    days = await session.execute(
        update(ActivityDailyPerson).where(ActivityDailyPerson.user_id == user_id).values(user_id=stand_in)
    )
    return DeletedUserData(scores.rowcount, events.rowcount, cheers.rowcount, days.rowcount)
