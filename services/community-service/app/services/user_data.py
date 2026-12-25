"""One person's data here: export it, or delete it when their account is deleted (ADR 0007).

Deletion removes their score and their cheers, and unlinks the rest: in ``score_events``,
``activity_daily_people`` and the entries of ``leaderboard_snapshots`` their id is replaced by
one new random id (the same everywhere, so "N different people this month" still counts them
once), which links to nobody. ``score_events`` rows are kept so their event ids still dedupe a
redelivered award; ``activity_daily_totals`` hold no person and are left as they are. A
tombstone in ``deleted_users`` makes every later score event for the id a no-op and refuses
its cheers. The circles module takes them out of their circles, passing on the ones they own
(ADR 0013). Every write for one person runs under ``lock_user()``, so an award being applied
concurrently either finishes before the deletion (and is then unlinked) or sees the tombstone.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.circles import membership as circles
from app.models import (
    ActivityDailyCheer,
    ActivityDailyPerson,
    DeletedUser,
    ScoreEvent,
    UserScore,
    utcnow,
)


@dataclass
class DeletedUserData:
    scores: int
    cheers: int
    score_events_unlinked: int
    days_unlinked: int
    snapshots_unlinked: int
    circles: int


async def lock_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    """Serialise writes for one person until the transaction ends."""
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"leaderboard-user:{user_id}"}
    )


async def is_deleted(session: AsyncSession, user_id: uuid.UUID) -> bool:
    return await session.get(DeletedUser, user_id) is not None


async def _snapshot_entries(session: AsyncSession, user_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            text(
                """
                SELECT s.snapshot_type, s.period_start, s.period_end, s.created_at, e.entry
                FROM leaderboard_snapshots s,
                     jsonb_array_elements(CASE WHEN jsonb_typeof(s.data) = 'array' THEN s.data ELSE '[]'::jsonb END)
                         AS e(entry)
                WHERE e.entry->>'user_id' = :uid
                ORDER BY s.created_at, s.id
                """
            ),
            {"uid": str(user_id)},
        )
    ).all()
    return [
        {
            "snapshot_type": r.snapshot_type,
            "period_start": r.period_start,
            "period_end": r.period_end,
            "created_at": r.created_at,
            "rank": r.entry.get("rank"),
            "total_points": r.entry.get("total_points"),
            "monthly_points": r.entry.get("monthly_points"),
        }
        for r in rows
    ]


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
        "leaderboard_snapshots": await _snapshot_entries(session, user_id),
        "circles": await circles.export_person(session, user_id),
    }


_UNLINK_SNAPSHOTS = text(
    """
    UPDATE leaderboard_snapshots s
    SET data = (
        SELECT jsonb_agg(
                   CASE WHEN e.entry->>'user_id' = :uid
                        THEN jsonb_set(e.entry, '{user_id}', to_jsonb(CAST(:stand_in AS text)))
                        ELSE e.entry END
                   ORDER BY e.ord)
        FROM jsonb_array_elements(s.data) WITH ORDINALITY AS e(entry, ord)
    )
    WHERE jsonb_typeof(s.data) = 'array'
      AND s.data @> jsonb_build_array(jsonb_build_object('user_id', CAST(:uid AS text)))
    """
)


async def delete_user_data(session: AsyncSession, user_id: uuid.UUID) -> DeletedUserData:
    """Delete or unlink everything about the person (the caller commits). Safe to repeat."""
    await lock_user(session, user_id)
    await session.execute(
        pg_insert(DeletedUser).values(user_id=user_id, deleted_at=utcnow()).on_conflict_do_nothing()
    )
    stand_in = uuid.uuid4()  # new for every deleted account, stored nowhere else
    scores = await session.execute(delete(UserScore).where(UserScore.user_id == user_id))
    cheers = await session.execute(delete(ActivityDailyCheer).where(ActivityDailyCheer.user_id == user_id))
    events = await session.execute(
        update(ScoreEvent).where(ScoreEvent.user_id == user_id).values(user_id=stand_in)
    )
    days = await session.execute(
        update(ActivityDailyPerson).where(ActivityDailyPerson.user_id == user_id).values(user_id=stand_in)
    )
    snapshots = await session.execute(_UNLINK_SNAPSHOTS, {"uid": str(user_id), "stand_in": str(stand_in)})
    circles_left = await circles.remove_person(session, user_id)
    return DeletedUserData(
        scores.rowcount, cheers.rowcount, events.rowcount, days.rowcount, snapshots.rowcount, circles_left
    )
