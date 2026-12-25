"""What one member sees of the circle's challenges (ADR 0013): the same days as in its weeks
(``numbers.py``), and whether the target was reached, which can say more than they may know."""

from __future__ import annotations

import datetime as dt
import uuid

from pydantic import BaseModel, TypeAdapter
from sqlalchemy import Row, ScalarSelect, func, select

from eco_common.enums import IMPACT_METRICS

from app.circles.calendar import ONE_DAY, local_day, unsettled_day
from app.circles.counting import LATE
from app.circles.models import Circle, CircleChallenge, CircleChallengeTotal
from app.circles.schemas import ChallengeSeen, ChallengeState


class _Day(BaseModel, extra="allow"):  # and one number per impact metric
    added_on: dt.date
    logs: int


class _Challenge(BaseModel):
    id: uuid.UUID
    activity_id: uuid.UUID
    activity_title: str
    target: int
    starts_at: dt.datetime
    ends_at: dt.datetime
    days: list[_Day] | None


_challenges = TypeAdapter(list[_Challenge])


def latest_two() -> ScalarSelect:
    """A column for a query on ``Circle``: its last two challenges that weren't cancelled, with
    their days, as one JSON value: so they come in the same statement, and row, as the rest."""
    totals = CircleChallengeTotal.__table__
    days = (
        select(func.jsonb_agg(totals.table_valued()))
        .where(totals.c.challenge_id == CircleChallenge.id)
        .correlate(CircleChallenge).scalar_subquery()
    )
    latest = (
        select(
            CircleChallenge.id, CircleChallenge.activity_id, CircleChallenge.activity_title, CircleChallenge.target,
            CircleChallenge.starts_at, CircleChallenge.ends_at, days.label("days"),
        )
        .where(CircleChallenge.circle_id == Circle.id, CircleChallenge.cancelled_at.is_(None))
        .order_by(CircleChallenge.starts_at.desc())
        .limit(2)
        .correlate(Circle).subquery("latest")
    )
    return select(func.jsonb_agg(latest.table_valued())).correlate(Circle).scalar_subquery()


def seen_by(circle: Row, now: dt.datetime, *, shown: bool) -> list[ChallengeSeen]:
    """The two of ``circle.latest_two`` as the member may see them. ``shown``: their numbers show."""
    newest_first = sorted(_challenges.validate_python(circle.latest_two or []), key=lambda c: c.starts_at, reverse=True)
    return [_seen(challenge, circle, now, shown) for challenge in newest_first]


def _state(challenge: _Challenge, now: dt.datetime, time_zone: str) -> ChallengeState:
    if now < challenge.starts_at:
        return ChallengeState.UPCOMING
    if now < challenge.ends_at:
        return ChallengeState.RUNNING
    # The last logs may arrive on this day, and are shown once it has settled.
    if unsettled_day(now, time_zone) <= local_day(challenge.ends_at + LATE, time_zone):
        return ChallengeState.CLOSING
    return ChallengeState.FINISHED


def _seen(challenge: _Challenge, circle: Row, now: dt.datetime, shown: bool) -> ChallengeSeen:
    state = _state(challenge, now, circle.time_zone)
    starts_on = local_day(challenge.starts_at, circle.time_zone)
    ends_on = local_day(challenge.ends_at, circle.time_zone) - ONE_DAY
    seen = ChallengeSeen(**challenge.model_dump(exclude={"days"}), starts_on=starts_on, ends_on=ends_on, state=state)
    joined = local_day(circle.joined_at, circle.time_zone)
    if not shown or joined >= ends_on:  # as for a week: after its last day only late logs would be left
        return seen
    settled = [day for day in challenge.days or () if day.added_on < unsettled_day(now, circle.time_zone)]
    mine = [day for day in settled if day.added_on > joined]
    seen.logs = sum(day.logs for day in mine)
    totals = {metric: round(float(sum(getattr(day, metric) for day in mine)), 3) for metric in IMPACT_METRICS}
    seen.impact = {metric: total for metric, total in totals.items() if total}
    if joined < starts_on:
        seen.reached = seen.logs >= challenge.target
        return seen
    seen.counted_from = joined + ONE_DAY
    if state is ChallengeState.FINISHED:
        # From every day. Before, the day this turned true would give away the total from before they joined.
        seen.reached = sum(day.logs for day in settled) >= challenge.target
    return seen
