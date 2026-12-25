"""What members see of a challenge, and what they can't work out from it (ADR 0013)."""

from __future__ import annotations

import datetime as dt
import uuid

import pytest
from sqlalchemy import update

from app.circles.models import CircleChallenge, CircleChallengeTotal
from tests.test_circles_challenge_counting import BIKE, biked
from tests.test_circles_counting_window import agree, count_since_before
from tests.test_circles_invites import ME, MEMBER, OWNER, new_code
from tests.test_circles_membership import make_circle
from tests.test_circles_numbers import add, at
from tests.test_event_envelope import _deliver

pytestmark = pytest.mark.usefixtures("circles_on")

NOTHING = {"counted_from": None, "logs": None, "impact": None, "reached": None}


@pytest.fixture
def seen(circles_as):
    async def read(person, circle_id, *fields, which="challenge") -> dict | tuple:
        challenge = (await circles_as(person, "GET", f"/{circle_id}")).json()[which]
        return tuple(challenge[f] for f in fields) if fields else challenge

    return read


async def add_challenge(session_factory, circle_id, first, last, days=None, target=10) -> str:
    """From one December day to another, with so many logs counted on each of ``days``."""
    row = CircleChallenge(id=uuid.uuid4(), circle_id=circle_id, activity_id=BIKE, activity_title="Bike", target=target,
                          starts_at=at(first, 0, 0), ends_at=at(last, 0, 0) + dt.timedelta(days=1))
    async with session_factory() as session:
        session.add(row)
        await session.flush()
        session.add_all(CircleChallengeTotal(challenge_id=row.id, added_on=dt.date(2026, 12, day), logs=logs, co2_kg=logs / 10)
                        for day, logs in (days or {}).items())
        await session.commit()
    return str(row.id)


async def three(session_factory, joined: int = 3, people=(OWNER, MEMBER, ME)) -> uuid.UUID:
    """A circle that has counted since the 10th; the last of ``people`` joined on this day."""
    circle_id = await make_circle(session_factory, [*((p, 0) for p in people[:-1]), (people[-1], joined - 1)])
    await count_since_before(session_factory, circle_id)
    return circle_id


@pytest.mark.asyncio
async def test_from_upcoming_to_finished(seen, session_factory, circle_clock) -> None:
    circle_id = await three(session_factory)
    challenge_id = await add_challenge(session_factory, circle_id, 16, 18, {16: 4, 18: 5, 19: 1, 20: 2, 21: 8})
    states = {}
    for moment in (at(15, 23), at(16, 0, 0), at(17, 0, 4), at(17, 0, 5), at(18, 23), at(19, 0, 0), at(20, 0, 6),
                   at(21, 0, 4), at(21, 0, 6), at(22, 0, 4), at(22, 0, 5)):
        circle_clock(moment)
        states[moment] = await seen(OWNER, circle_id, "state", "logs", "impact", "reached")
    assert list(states.values()) == [
        ("upcoming", 0, {}, False), ("running", 0, {}, False), ("running", 0, {}, False),
        ("running", 4, {"co2_kg": 0.4}, False), ("running", 4, {"co2_kg": 0.4}, False),
        ("closing", 4, {"co2_kg": 0.4}, False), ("closing", 10, {"co2_kg": 1.0}, True),
        ("closing", 10, {"co2_kg": 1.0}, True), ("closing", 12, {"co2_kg": 1.2}, True),
        ("closing", 12, {"co2_kg": 1.2}, True), ("finished", 20, {"co2_kg": 2.0}, True)]
    assert await seen(OWNER, circle_id) == {
        "id": challenge_id, "activity_id": str(BIKE), "activity_title": "Bike", "activity_noun": None, "target": 10,
        "starts_on": "2026-12-16", "ends_on": "2026-12-18", "state": "finished", "counted_from": None, "logs": 20, "impact": {"co2_kg": 2.0},
        "reached": True}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("joined", "running", "finished"),
    [
        (15, (None, 15, True), (None, 31, True)),  # the day before it: all of it
        (16, ("2026-12-17", 14, None), ("2026-12-17", 30, True)),
        (18, ("2026-12-19", 8, None), ("2026-12-19", 24, True)),
        (19, (None, None, None), ("2026-12-20", 16, True)),  # on the 20th their numbers are still starting
        (20, (None, None, None), (None, None, None)),  # its last day: only late logs would be left
        (21, (None, None, None), (None, None, None)),
    ],
)
async def test_a_joiner_sees_only_later_days(
    seen, circles_as, session_factory, circle_clock, joined, running, finished
) -> None:
    circle_id = await three(session_factory, joined)
    await add_challenge(session_factory, circle_id, 16, 20, {16: 1, 17: 2, 18: 4, 19: 8, 20: 16}, target=15)
    await add(session_factory, circle_id, {(14, 16): 1, (14, 17): 2, (14, 18): 4, (14, 19): 8, (14, 20): 16})
    fields = "counted_from", "logs", "reached"
    circle_clock(at(20))
    assert await seen(ME, circle_id, *fields) == running and await seen(OWNER, circle_id, *fields) == (None, 15, True)
    circle_clock(at(23))
    assert await seen(ME, circle_id, "state") == ("closing",)
    if finished[0]:  # everyone else has seen it reached
        assert await seen(ME, circle_id, *fields) == (finished[0], finished[1], None)
    circle_clock(at(24))
    whole = (await circles_as(ME, "GET", f"/{circle_id}")).json()
    assert tuple(whole["challenge"][f] for f in fields) == finished
    # The same days as in the week, so one minus the other says nothing.
    if finished[1] is not None:
        assert whole["numbers"]["last_week"]["logs"] == whole["challenge"]["logs"]


@pytest.mark.asyncio
async def test_a_joiner_learns_that_it_failed_at_the_end(seen, session_factory, circle_clock) -> None:
    circle_id = await three(session_factory, 17)
    await add_challenge(session_factory, circle_id, 16, 18, {16: 4, 18: 5})
    circle_clock(at(22))
    assert await seen(ME, circle_id, "logs", "reached") == (5, False)


@pytest.mark.asyncio
async def test_hidden_numbers_hide_the_challenges_too(seen, circles_as, session_factory, circle_clock) -> None:
    circle_clock(at(21))
    alone, pair = await make_circle(session_factory, [(OWNER, 0)]), await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1)])
    for circle_id in (alone, pair):
        await add_challenge(session_factory, circle_id, 14, 16, {15: 99})
        await add_challenge(session_factory, circle_id, 21, 27)

    async def expect(circle_id, person, which="challenge", **numbers) -> None:
        got = await seen(person, circle_id, *NOTHING, which=which)
        assert got == tuple((NOTHING | numbers).values()), (person, which)

    async def log_both(day: int) -> None:
        for person in (OWNER, MEMBER):
            assert await _deliver(biked(person, at(day, 13), at(day, 14), impact={"co2_kg": 1})) == "ack"

    await agree(circles_as, pair, OWNER)
    await log_both(21)  # agreed, but not midnight yet
    circle_clock(at(22, 15))
    await log_both(22)
    for which in ("challenge", "previous_challenge"):
        for circle_id in (alone, pair):  # starting, or alone
            await expect(circle_id, OWNER, which)
    circle_clock(at(23, 15))
    await expect(pair, OWNER, logs=2, impact={"co2_kg": 2.0}, reached=False)
    await log_both(23)
    await agree(circles_as, pair, MEMBER, False)  # today's go
    for which in ("challenge", "previous_challenge"):
        await expect(pair, OWNER, which)
    await log_both(23)
    code = {"code": await new_code(circles_as, pair), "consent_version": 1}
    assert (await circles_as(ME, "POST", "/join", code)).status_code == 201
    circle_clock(at(24, 15))
    for person in (OWNER, MEMBER, ME):
        await expect(pair, person)
    await log_both(24)
    circle_clock(at(25))
    # The 22nd, which the pair had seen already, and the 24th; the 23rd is lost to everyone.
    for person in (OWNER, MEMBER):
        await expect(pair, person, logs=4, impact={"co2_kg": 4.0}, reached=False)
    await expect(pair, ME, logs=2, impact={"co2_kg": 2.0}, counted_from="2026-12-24")
    await expect(pair, ME, "previous_challenge")


@pytest.mark.asyncio
async def test_the_last_two(seen, session_factory, circle_clock) -> None:
    circle_id = await three(session_factory)
    await add_challenge(session_factory, await three(session_factory), 24, 26)  # another circle's
    oldest, older = [await add_challenge(session_factory, circle_id, *days, {15: 1}) for days in ((11, 13), (14, 16))]

    async def both() -> list:
        return [(await seen(OWNER, circle_id, "id", which=which))[0] for which in ("challenge", "previous_challenge")]

    assert await both() == [older, oldest]
    upcoming = await add_challenge(session_factory, circle_id, 26, 28)
    assert await both() == [upcoming, older]
    assert await seen(OWNER, circle_id, "logs", "state", which="previous_challenge") == (1, "finished")


@pytest.mark.asyncio
async def test_a_blank_noun_from_before_the_rule_can_still_be_read(circles_as, session_factory, circle_clock) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0)])
    await add_challenge(session_factory, circle_id, 21, 27)
    old = {"one": "\u3164", "many": "\u2800"}
    async with session_factory() as session:
        await session.execute(update(CircleChallenge).values(activity_noun=old))
        await session.commit()
    answer = await circles_as(OWNER, "GET", f"/{circle_id}")
    assert (answer.status_code, answer.json()["challenge"]["activity_noun"]) == (200, old)
