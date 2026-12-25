"""How a log reaches a circle's challenge (ADR 0013)."""

from __future__ import annotations

import asyncio
import datetime as dt
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import update

from app.circles import challenges, counting, membership
from app.circles.membership import lock_circle
from app.circles.models import Circle, CircleChallenge, CircleChallengeTotal
from app.services.user_data import lock_user
from tests.test_circles_counting import (  # noqa: F401 (fixtures)
    JOINED, LAST_CALL, NOW, OTHER, TICK, circle, counting_on, logged, totals,
)
from tests.test_circles_invites import ME, MEMBER, OWNER
from tests.test_circles_join import until_waiting
from tests.test_circles_membership import rows_of
from tests.test_event_envelope import _deliver

BIKE = uuid.uuid4()
START, END = (dt.datetime(2026, 12, day, 23, tzinfo=dt.UTC) for day in (17, 22))  # the 18th to the 22nd in Berlin
LATE = dt.timedelta(hours=48)


@pytest.fixture
def challenge(session_factory):
    async def add(circle_id, *, starts_at=START, ends_at=END, cancelled_at=None) -> uuid.UUID:
        row = CircleChallenge(id=uuid.uuid4(), circle_id=circle_id, activity_id=BIKE, activity_title="Bike", target=5,
                              starts_at=starts_at, ends_at=ends_at, cancelled_at=cancelled_at)
        async with session_factory() as session:
            session.add(row)
            await session.commit()
        return row.id

    return add


def biked(person, done_at, occurred_at=None, activity=BIKE, impact=None) -> dict:
    event = logged(person, done_at, occurred_at)
    event["data"] |= {"activity_id": str(activity)} | ({"impact": impact} if impact else {})
    return event


async def counted(session_factory) -> dict:
    rows = await rows_of(session_factory, CircleChallengeTotal)
    return {(r.challenge_id, r.added_on): r.logs for r in rows}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("event", "counts"),
    [
        (biked(OWNER, START), True),
        (biked(OWNER, START - TICK), False),
        (biked(OWNER, END - TICK), True),
        (biked(OWNER, END), False),
        (biked(OWNER, END - TICK, END + LATE - TICK), True),
        (biked(OWNER, END - TICK, END + LATE), False),
        (biked(OWNER, START, activity=uuid.uuid4()), False),
        (biked(OWNER, None, START), False),
        (biked(OTHER, START), False),
    ],
)
async def test_which_logs_count(session_factory, circle, challenge, event, counts) -> None:  # noqa: F811
    challenge_id = await challenge(await circle())
    assert await _deliver(event) == "ack"
    assert await counted(session_factory) == ({(challenge_id, NOW.date()): 1} if counts else {})


@pytest.mark.asyncio
async def test_the_rules_for_people_and_circles_are_the_weeks(session_factory, circle, challenge) -> None:  # noqa: F811
    counts = await circle()
    long_ago = {"starts_at": JOINED - dt.timedelta(days=9), "ends_at": NOW}
    running = await challenge(counts, **long_ago)
    await challenge(await circle(counts=False), **long_ago)
    await challenge(counts, starts_at=NOW, ends_at=NOW + dt.timedelta(days=3))
    await challenge(await circle(), cancelled_at=NOW, **long_ago)
    assert await _deliver(biked(ME, JOINED - TICK)) == "ack"
    assert await counted(session_factory) == {} == await totals(session_factory)
    assert await _deliver(biked(ME, JOINED, LAST_CALL)) == "ack"  # too late for its week, but not for this
    assert await counted(session_factory) == {(running, NOW.date()): 1} and await totals(session_factory) == {}
    assert await _deliver(biked(ME, NOW - TICK)) == "ack"
    assert len(await totals(session_factory)) == 2 and list((await counted(session_factory)).values()) == [2]


@pytest.mark.asyncio
async def test_impact_adds_up_once_per_event(session_factory, circle, challenge, circle_clock) -> None:  # noqa: F811
    await challenge(await circle())
    first = biked(ME, START, impact={"co2_kg": 1.2345, "trees": 2, "future_metric": 9})
    for event in (first, first, biked(OWNER, START, impact={"co2_kg": 1e9, "water_l": 0.5})):  # one redelivery
        assert await _deliver(event) == "ack"
    (row,) = await rows_of(session_factory, CircleChallengeTotal)
    assert (row.logs, row.co2_kg, row.water_l, row.waste_kg, row.trees) == (
        2, Decimal("10001.234"), Decimal("0.5"), 0, 2)
    circle_clock(NOW + dt.timedelta(hours=1))  # past midnight in Berlin
    assert await _deliver(biked(ME, START)) == "ack"
    assert [day.day for _, day in sorted(await counted(session_factory))] == [25, 26]


@pytest.mark.asyncio
async def test_a_challenge_over_a_clock_change(session_factory, circle, challenge, circle_clock) -> None:  # noqa: F811
    circle_id = await circle()
    async with session_factory() as session:  # Berlin's clocks go back on 25 October: 73 hours
        await session.execute(update(Circle).values(counting_since=START - dt.timedelta(days=90)))
        await session.execute(update(membership.CircleMember).values(joined_at=START - dt.timedelta(days=90)))
        circle_clock(dt.datetime(2026, 10, 23, 12, tzinfo=dt.UTC))
        made = await challenges.create(session, circle_id, activity_id=BIKE, title="Bike", target=5, days=3)
        await session.commit()
    circle_clock(NOW)
    end = dt.datetime(2026, 10, 26, 23, tzinfo=dt.UTC)
    for done_at, logs in ((end - TICK, 1), (end, 1), (dt.datetime(2026, 10, 23, 22, tzinfo=dt.UTC), 2)):
        assert await _deliver(biked(OWNER, done_at)) == "ack"
        assert await counted(session_factory) == {(made.id, NOW.date()): logs}


@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["change", "log"])
@pytest.mark.parametrize("what", ["cancel", "stop"])
async def test_a_log_and_a_change_at_the_same_moment(session_factory, circle, challenge, what, first) -> None:  # noqa: F811
    circle_id = await circle()
    challenge_id = await challenge(circle_id, ends_at=NOW + dt.timedelta(days=1))
    async with session_factory() as session:
        session.add(CircleChallengeTotal(challenge_id=challenge_id, added_on=NOW.date() - dt.timedelta(days=1), logs=7))
        await session.commit()

    async def change(session) -> None:
        await lock_user(session, MEMBER)
        if what == "stop":  # three become two
            await membership.leave(session, circle_id, MEMBER, None)
        else:
            await lock_circle(session, circle_id)
            assert await challenges.cancel(session, circle_id, challenge_id)

    async def log(session) -> None:
        await counting.count_log(session, ME, activity_id=BIKE, impact={}, done_at=NOW, occurred_at=NOW)

    async def run(step) -> None:
        async with session_factory() as session:
            await step(session)
            await session.commit()

    ahead, behind = (change, log) if first == "change" else (log, change)
    async with session_factory() as session:
        await ahead(session)
        waiting = asyncio.ensure_future(run(behind))
        await until_waiting(session_factory, 1)
        await session.commit()
    await asyncio.wait_for(waiting, 10)
    # What was shown stays; today's goes when counting stops, whichever came first.
    assert list((await counted(session_factory)).values()) == ([7, 1] if (what, first) == ("cancel", "log") else [7])


@pytest.mark.asyncio
@pytest.mark.parametrize(("minute", "left"), [(4, [24]), (6, [24, 25])])
async def test_stopping_removes_only_what_was_not_shown_yet(
    session_factory, circle, challenge, circle_clock, minute, left  # noqa: F811
) -> None:
    ids = [await challenge(await circle()) for _ in range(2)]
    async with session_factory() as session:
        session.add_all(CircleChallengeTotal(challenge_id=c, added_on=dt.date(2026, 12, day), logs=1)
                        for c in ids for day in (24, 25, 26))
        await session.commit()
        circle_clock(dt.datetime(2026, 12, 25, 23, minute, tzinfo=dt.UTC))
        stopping = (await session.get(CircleChallenge, ids[0])).circle_id
        await membership.leave(session, stopping, MEMBER, None)
        await session.commit()
    rows = await counted(session_factory)
    assert [sorted(day.day for c, day in rows if c == one) for one in ids] == [left, [24, 25, 26]]


@pytest.mark.asyncio
async def test_people_of_the_same_challenges_at_once(session_factory, circle, challenge) -> None:  # noqa: F811
    ids = [await challenge(await circle()) for _ in range(3)]
    bodies = [biked(person, START) for person in (ME, MEMBER) for _ in range(10)]
    assert set(await asyncio.wait_for(asyncio.gather(*map(_deliver, bodies)), 30)) == {"ack"}
    assert await counted(session_factory) == {(c, NOW.date()): 20 for c in ids}
