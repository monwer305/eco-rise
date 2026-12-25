"""How a log reaches a circle: from the queue to circle_week_totals (ADR 0013)."""

from __future__ import annotations

import asyncio
import datetime as dt
import uuid

import pytest
from sqlalchemy import select, update

from app.circles import membership, moderation, service
from app.circles.membership import lock_circle
from app.circles.models import Circle, CircleWeekTotal
from app.config_utils import ConfigMapper
from app.services.user_data import delete_user_data, lock_user
from tests.test_circles_counting_window import BEFORE, count_since_before
from tests.test_circles_invites import ME, MEMBER, OWNER
from tests.test_circles_join import circle_locked, until_waiting
from tests.test_circles_membership import delete_person, make_circle, rows_of
from tests.test_event_envelope import _deliver, _envelope, _legacy, _state

OTHER = uuid.uuid4()
TICK = dt.timedelta(microseconds=1)
JOINED = dt.datetime(2026, 12, 11, tzinfo=dt.UTC)  # ME, day 10 in make_circle
WEEK_END = dt.datetime(2026, 12, 13, 23, tzinfo=dt.UTC)  # Sunday midnight in Berlin
LAST_CALL = WEEK_END + dt.timedelta(hours=48)
NOW = dt.datetime(2026, 12, 25, 22, 30, tzinfo=dt.UTC)  # circle_clock's
WEEKS = {day: dt.date(2026, 12, day) for day in (7, 14, 21, 28)}


@pytest.fixture(autouse=True)
def counting_on(monkeypatch, circle_clock):
    monkeypatch.setattr(ConfigMapper.get(), "CIRCLES_ENABLED", True)
    return circle_clock


@pytest.fixture
def circle(session_factory):
    """``await circle(people)``: a circle in Berlin that has counted since BEFORE."""
    async def make(people=((OWNER, 0), (MEMBER, 1), (ME, 10)), time_zone="Europe/Berlin", counts=True) -> uuid.UUID:
        circle_id = await make_circle(session_factory, list(people))
        async with session_factory() as session:
            await session.execute(update(Circle).where(Circle.id == circle_id).values(time_zone=time_zone))
            await session.commit()
        if counts:
            await count_since_before(session_factory, circle_id)
        return circle_id

    return make


def logged(person, done_at: dt.datetime | None, occurred_at: dt.datetime | None = None, points: int = 10) -> dict:
    event = _envelope(uuid.uuid4(), person, points)
    if done_at is not None:
        event["data"]["done_at"] = done_at.isoformat()
    return event | {"occurred_at": (occurred_at or done_at or NOW).isoformat()}


async def totals(session_factory) -> dict:
    rows = await rows_of(session_factory, CircleWeekTotal)
    return {(r.circle_id, r.week_start, r.added_on): r.logs for r in rows}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("event", "week"),
    [
        (logged(ME, JOINED), 7),
        (logged(ME, JOINED - TICK), None),
        (logged(OWNER, BEFORE), 7),
        (logged(OWNER, BEFORE - TICK), None),
        (logged(OWNER, WEEK_END - TICK, LAST_CALL - TICK), 7),
        (logged(OWNER, WEEK_END - TICK, LAST_CALL), None),
        (logged(OWNER, WEEK_END, LAST_CALL), 14),
        (logged(OWNER, NOW + dt.timedelta(days=7)), 21),  # a clock ahead of ours: now
        (logged(OWNER, NOW, points=0), 21),
        (logged(OWNER, None), None),
        (_legacy(uuid.uuid4(), OWNER) | {"done_at": NOW.isoformat()}, None),
        (logged(OTHER, NOW), None),
    ],
)
async def test_which_logs_count(session_factory, circle, event, week) -> None:
    circle_id = await circle()
    assert await _deliver(event) == "ack"
    assert await totals(session_factory) == ({(circle_id, WEEKS[week], NOW.date()): 1} if week else {})
    assert len(await rows_of(session_factory, CircleWeekTotal)) <= 1 and (await _state(session_factory, ME))[0] == 1


@pytest.mark.asyncio
async def test_once_in_every_circle_on_its_own_calendar(session_factory, circle, circle_clock, monkeypatch) -> None:
    now = dt.datetime(2026, 12, 27, 23, 30, tzinfo=dt.UTC)  # Monday in Berlin, Sunday in Pago Pago
    circle_clock(now)
    berlin, pago = await circle(), await circle(time_zone="Pacific/Pago_Pago")
    await circle(counts=False)
    await circle(people=[(OWNER, 0), (MEMBER, 1), (OTHER, 2)])
    event = logged(ME, now)
    for body in (event, event, logged(ME, now)):  # the second is a redelivery
        assert await _deliver(body) == "ack"
    expected = {(berlin, WEEKS[28], dt.date(2026, 12, 28)): 2, (pago, WEEKS[21], dt.date(2026, 12, 27)): 2}
    assert await totals(session_factory) == expected

    monkeypatch.setattr(ConfigMapper.get(), "CIRCLES_ENABLED", False)
    assert await _deliver(logged(ME, now)) == "ack" and await totals(session_factory) == expected
    await delete_person(session_factory, ME)
    monkeypatch.setattr(ConfigMapper.get(), "CIRCLES_ENABLED", True)
    assert await _deliver(logged(ME, now)) == "ack"  # sent before the deletion, still in the queue
    assert await totals(session_factory) == {}  # three became two: today's went with the change


async def _change(session, what: str, circle_id) -> None:
    if what == "deletion":
        await delete_user_data(session, ME)
        return
    person = {"leave": ME, "stop": MEMBER}.get(what, OWNER)
    await lock_user(session, person)
    if what in ("leave", "stop"):
        await membership.leave(session, circle_id, person, None)
        return
    await lock_circle(session, circle_id)
    if what == "removal":
        await moderation.remove_member(session, circle_id, ME, None)
    else:
        await service.close_circle(session, circle_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["change", "log"])
@pytest.mark.parametrize("what", ["leave", "removal", "deletion", "stop", "close"])
async def test_a_log_and_a_change_at_the_same_moment(session_factory, circle, what, first) -> None:
    # A fourth member keeps the circle counting without ME; without MEMBER, three become two.
    circle_id = await circle([(OWNER, 0), (MEMBER, 1), (ME, 2), *([(OTHER, 3)] if what != "stop" else [])])

    async def change() -> None:
        async with session_factory() as session:
            await _change(session, what, circle_id)
            await session.commit()

    async with session_factory() as ahead:  # holds its locks until the other one is stuck on them
        if first == "change":
            await _change(ahead, what, circle_id)
            behind = asyncio.ensure_future(_deliver(logged(ME, NOW)))
        else:
            await membership.counting.count_log(ahead, ME, activity_id=None, impact={}, done_at=NOW, occurred_at=NOW)
            behind = asyncio.ensure_future(change())
        await until_waiting(session_factory, 1)
        await ahead.commit()
    assert await asyncio.wait_for(behind, 10) in ("ack", None)
    # Counted before they left, it stays in the sum; today's rows go when counting stops.
    stays = first == "log" and what in ("leave", "removal", "deletion")
    assert list((await totals(session_factory)).values()) == ([1] if stays else [])


@pytest.mark.asyncio
async def test_the_day_is_read_after_waiting_for_the_circle(session_factory, circle, circle_clock) -> None:
    circle_id = await circle()
    async with circle_locked(session_factory, circle_id, _deliver(logged(ME, NOW))) as (_, (delivering,)):
        circle_clock(NOW + dt.timedelta(hours=1))
    assert await asyncio.wait_for(delivering, 10) == "ack"
    assert await totals(session_factory) == {(circle_id, WEEKS[21], dt.date(2026, 12, 26)): 1}


@pytest.mark.asyncio
async def test_circles_are_locked_in_order_and_before_the_shared_counters(session_factory, circle) -> None:
    ids = sorted([await circle() for _ in range(3)])
    waiting, others = logged(ME, NOW), logged(OTHER, NOW)
    others["data"]["activity_id"] = waiting["data"]["activity_id"]
    async with session_factory() as holder, session_factory() as other:
        await lock_circle(holder, ids[0])
        behind = asyncio.ensure_future(_deliver(waiting))
        await until_waiting(session_factory, 1)
        free = (await other.scalars(select(Circle.id).with_for_update(skip_locked=True))).all()
        await other.rollback()
        # Someone else's log of the same activity doesn't wait for this circle.
        theirs = asyncio.ensure_future(_deliver(others))
        done, _ = await asyncio.wait([theirs], timeout=5)
    assert await asyncio.wait_for(asyncio.gather(behind, theirs), 10) == ["ack", "ack"]
    assert sorted(free) == ids[1:] and theirs in done


@pytest.mark.asyncio
async def test_people_of_the_same_circles_at_once(session_factory, circle) -> None:
    ids = [await circle() for _ in range(2)]
    bodies = [logged(person, NOW) for person in (ME, MEMBER) for _ in range(10)]
    assert set(await asyncio.wait_for(asyncio.gather(*map(_deliver, bodies)), 30)) == {"ack"}
    assert await totals(session_factory) == {(c, WEEKS[21], NOW.date()): 20 for c in ids}
