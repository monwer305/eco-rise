"""When a circle's numbers are counted, and counting a log in them (ADR 0013).

While they're hidden, nothing is added to them, ever: a total that had grown out of sight would
tell one member what the others did as soon as it showed.
"""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.enums import IMPACT_METRICS

from app.circles.calendar import local_day, next_midnight, start_of_day, unsettled_day, week_start
from app.circles.models import Circle, CircleChallenge, CircleChallengeTotal, CircleMember, CircleWeekTotal
from app.models import utcnow

LATE = dt.timedelta(hours=48)  # after its week or challenge ended, a log can still reach our API and count
ENOUGH_MEMBERS = 3  # to count without asking; a pair counts when both agreed


async def start_or_stop(session: AsyncSession, circle_id: uuid.UUID) -> None:
    """Bring ``counting_since`` in line with who is in the circle and what they agreed to. The
    caller holds the circle's lock, so the time read here is later than any log counted before."""
    circle = (
        await session.execute(select(Circle.time_zone, Circle.counting_since).where(Circle.id == circle_id))
    ).one()
    agreed = (await session.scalars(select(CircleMember.show_pair_totals).where(CircleMember.circle_id == circle_id))).all()
    counts = len(agreed) >= ENOUGH_MEMBERS or (len(agreed) == 2 and all(agreed))
    if counts == (circle.counting_since is not None):
        return  # an agreed pair that gains a member keeps its start
    now = utcnow()
    since = next_midnight(now, circle.time_zone) if counts else None
    await session.execute(update(Circle).where(Circle.id == circle_id).values(counting_since=since))
    if not counts:  # these were never shown, and part of a day would say more than a whole one
        unshown = unsettled_day(now, circle.time_zone)
        await session.execute(
            delete(CircleWeekTotal).where(CircleWeekTotal.circle_id == circle_id, CircleWeekTotal.added_on >= unshown)
        )
        theirs = select(CircleChallenge.id).where(CircleChallenge.circle_id == circle_id)
        await session.execute(
            delete(CircleChallengeTotal).where(
                CircleChallengeTotal.challenge_id.in_(theirs), CircleChallengeTotal.added_on >= unshown
            )
        )


async def count_log(
    session: AsyncSession, user_id: uuid.UUID, *, activity_id: uuid.UUID | None, impact: dict[str, float],
    done_at: dt.datetime | None, occurred_at: dt.datetime,
) -> None:
    """Add a new log to the week it was done in, and to the challenge it is for, in every circle
    that may count it. ``impact`` is clean already (community.clean_impact). The caller holds the person's lock, but no counter's: this waits for circles whose members are changing."""
    if done_at is None:
        return  # an older app or producer: we can't show it was done after joining
    mine = select(CircleMember.circle_id).where(CircleMember.user_id == user_id)
    in_order = select(Circle.id).where(Circle.id.in_(mine)).order_by(Circle.id).with_for_update(read=True)
    locked = (await session.scalars(in_order)).all()
    if not locked:
        return
    # Under the locks, as all of this may have changed while we waited for them.
    now = utcnow()
    done_at = min(done_at, now)  # a producer's clock can be ahead
    query = (
        select(Circle.id, Circle.time_zone)
        .join(CircleMember, CircleMember.circle_id == Circle.id)
        .where(
            Circle.id.in_(locked),
            CircleMember.user_id == user_id,
            CircleMember.joined_at <= done_at,
            Circle.counting_since <= done_at,
        )
        .order_by(Circle.id)
    )
    circles = (await session.execute(query)).all()
    rows = []
    for circle in circles:
        week = week_start(local_day(done_at, circle.time_zone))
        if occurred_at < start_of_day(week + dt.timedelta(days=7), circle.time_zone) + LATE:
            added_on = local_day(now, circle.time_zone)
            rows.append({"circle_id": circle.id, "week_start": week, "added_on": added_on, "logs": 1})
    if rows:  # in the circles' order, so two people's logs can't wait for each other
        await session.execute(
            pg_insert(CircleWeekTotal)
            .values(rows)
            .on_conflict_do_update(
                index_elements=["circle_id", "week_start", "added_on"], set_={"logs": CircleWeekTotal.logs + 1}
            )
        )
    if circles and activity_id is not None:
        await _count_in_challenges(
            session, {circle.id: local_day(now, circle.time_zone) for circle in circles},
            activity_id=activity_id, impact=impact, done_at=done_at, occurred_at=occurred_at,
        )


async def _count_in_challenges(
    session: AsyncSession, today: dict[uuid.UUID, dt.date], *, activity_id: uuid.UUID, impact: dict[str, float],
    done_at: dt.datetime, occurred_at: dt.datetime,
) -> None:
    """``today`` has the locked circles that may count the log. At most one challenge in each fits:
    their days don't overlap. Whether the log's week still takes it doesn't matter here."""
    challenges = await session.execute(
        select(CircleChallenge.id, CircleChallenge.circle_id)
        .where(
            CircleChallenge.circle_id.in_(today),
            CircleChallenge.activity_id == activity_id,
            CircleChallenge.cancelled_at.is_(None),
            CircleChallenge.starts_at <= done_at,
            CircleChallenge.ends_at > done_at,
            CircleChallenge.ends_at > occurred_at - LATE,
        )
        .order_by(CircleChallenge.circle_id)
    )
    added = {"logs": 1, **{metric: impact.get(metric, 0) for metric in IMPACT_METRICS}}
    rows = [{"challenge_id": row.id, "added_on": today[row.circle_id], **added} for row in challenges]
    if rows:  # everyone's week rows come first, then these in the circles' order: no log waits for another in a ring
        insert = pg_insert(CircleChallengeTotal).values(rows)
        await session.execute(
            insert.on_conflict_do_update(
                index_elements=["challenge_id", "added_on"],
                set_={column: getattr(CircleChallengeTotal, column) + insert.excluded[column] for column in added},
            )
        )
