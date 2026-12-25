"""What members see of the circle's numbers, and what they can't work out (ADR 0013)."""

from __future__ import annotations

import datetime as dt

import pytest

from app.circles.counting import count_log
from app.circles.models import CircleWeekTotal
from tests.test_circles_counting import logged
from tests.test_circles_counting_window import agree, count_since_before, days
from tests.test_circles_invites import ME, MEMBER, OWNER, new_code
from tests.test_circles_membership import make_circle, member_ref
from tests.test_event_envelope import _deliver

pytestmark = pytest.mark.usefixtures("circles_on")

HIDDEN = {"first_shown_on": None, "updated_on": None, "this_week": None, "last_week": None}


def at(day: int, hour: int = 12, minute: int = 59) -> dt.datetime:
    """December 2026 in Berlin: Fridays are the 18th and the 25th."""
    return dt.datetime(2026, 12, day, hour, minute, tzinfo=dt.timezone(dt.timedelta(hours=1))).astimezone(dt.UTC)


@pytest.fixture
def numbers(circles_as):
    async def read(person, circle_id) -> dict:
        return (await circles_as(person, "GET", f"/{circle_id}")).json()["numbers"]

    return read


async def add(session_factory, circle_id, rows: dict[tuple[int, int], int]) -> None:
    async with session_factory() as session:
        session.add_all(CircleWeekTotal(circle_id=circle_id, week_start=dt.date(2026, 12, week), logs=logs,
                                        added_on=dt.date(2026, 12, day)) for (week, day), logs in rows.items())
        await session.commit()


def week(day: int, logs: int, counted_from: int | None = None) -> dict:
    return {"starts_on": f"2026-12-{day}", "ends_on": str(dt.date(2026, 12, day) + dt.timedelta(days=6)), "logs": logs,
            "counted_from": counted_from and f"2026-12-{counted_from}"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("joined", "this_week", "last_week"),
    [
        (13, week(21, 224), week(14, 31)),  # the Sunday before both weeks: all of them
        (14, week(21, 224), week(14, 30, 15)),
        (19, week(21, 224), week(14, 24, 20)),
        (20, week(21, 224), None),  # last week's last day: only late logs would be left
        (21, week(21, 224, 22), None),
        (22, week(21, 192, 23), None),
        (23, week(21, 128, 24), None),
        (24, None, None),
    ],
)
async def test_a_member_sees_what_was_added_after_the_day_they_joined(
    numbers, session_factory, circle_clock, joined, this_week, last_week
) -> None:
    circle_clock(at(25))
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1), (ME, joined - 1)])
    await count_since_before(session_factory, circle_id)
    await add(session_factory, circle_id, {
        (14, 14): 1, (14, 15): 2, (14, 19): 4, (14, 20): 8, (14, 21): 16,  # the last one late
        (21, 22): 32, (21, 23): 64, (21, 24): 128, (21, 25): 256, (7, 24): 512,  # today's, and an older week's
    })
    seen = await numbers(ME, circle_id)
    if this_week is None:
        assert seen == HIDDEN | {"state": "starting", "first_shown_on": "2026-12-26"}
    else:
        assert seen == {"state": "shown", "first_shown_on": None, "updated_on": "2026-12-25",
                        "this_week": this_week, "last_week": last_week}
    assert (await numbers(OWNER, circle_id))["this_week"] == week(21, 224)


@pytest.mark.asyncio
async def test_numbers_move_only_at_midnight(numbers, circles_as, session_factory, circle_clock) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1), (ME, 2)])
    await count_since_before(session_factory, circle_id)
    await add(session_factory, circle_id, {(21, 24): 3})
    seen = []
    for hour in (0, 12, 23):
        circle_clock(at(25, hour))
        assert await _deliver(logged(ME, at(25, hour))) == "ack"
        seen.append(await numbers(OWNER, circle_id))
    assert seen == seen[:1] * 3 and seen[0]["this_week"] == week(21, 3)
    circle_clock(at(26, 0))
    moved = await numbers(OWNER, circle_id)
    assert (moved["updated_on"], moved["this_week"]) == ("2026-12-26", week(21, 6))
    assert "numbers" not in (await circles_as(OWNER, "GET", "")).json()["items"][0]
    circle_clock(at(28, 0))  # Monday
    turned = await numbers(OWNER, circle_id)
    assert (turned["this_week"], turned["last_week"]) == (week(28, 0), week(21, 6))


@pytest.mark.asyncio
async def test_a_log_committed_after_midnight_moves_nothing_shown(numbers, session_factory, circle_clock) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1), (ME, 2)])
    await count_since_before(session_factory, circle_id)
    await add(session_factory, circle_id, {(21, 24): 3, (21, 25): 4})
    circle_clock(at(25, 23))
    async with session_factory() as slow:
        await count_log(slow, ME, activity_id=None, impact={}, done_at=at(25, 23), occurred_at=at(25, 23))
        circle_clock(at(26, 0, 0) + dt.timedelta(seconds=1))
        before = await numbers(OWNER, circle_id)
        await slow.commit()
    assert await numbers(OWNER, circle_id) == before
    circle_clock(at(26, 0, 4))
    assert await numbers(OWNER, circle_id) == before
    assert (before["updated_on"], before["this_week"]) == ("2026-12-25", week(21, 3))
    circle_clock(at(26, 0, 6))
    settled = await numbers(OWNER, circle_id)
    assert (settled["updated_on"], settled["this_week"]) == ("2026-12-26", week(21, 8))


@pytest.mark.asyncio
@pytest.mark.parametrize(("minute", "left"), [(2, [24]), (6, [24, 25])])
async def test_stopping_removes_what_was_not_shown_yet(circles_as, session_factory, circle_clock, minute, left) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1), (ME, 2)])
    await count_since_before(session_factory, circle_id)
    await add(session_factory, circle_id, {(21, 24): 3, (21, 25): 4, (21, 26): 5})
    circle_clock(at(26, 0, minute))
    assert (await circles_as(ME, "POST", f"/{circle_id}/leave")).status_code == 204
    assert [day.day for day in await days(session_factory)] == left


@pytest.mark.asyncio
async def test_nobody_ever_sees_what_was_logged_while_hidden(
    numbers, circles_as, session_factory, circle_clock
) -> None:
    circle_clock(at(21))
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1)])
    alone = await make_circle(session_factory, [(OWNER, 0)])
    assert await numbers(OWNER, alone) == HIDDEN | {"state": "too_few_members"}
    assert await numbers(OWNER, circle_id) == HIDDEN | {"state": "pair_not_agreed"}

    async def log_both(day: int) -> None:
        for person in (OWNER, MEMBER):
            assert await _deliver(logged(person, at(day, 13), at(day, 14))) == "ack"

    await log_both(21)
    await agree(circles_as, circle_id, OWNER)
    await log_both(21)  # agreed, but not midnight yet
    circle_clock(at(22, 15))
    assert await numbers(OWNER, circle_id) == HIDDEN | {"state": "starting", "first_shown_on": "2026-12-23"}
    await log_both(22)
    await log_both(21)  # an outbox that was late
    circle_clock(at(23, 15))
    assert (await numbers(OWNER, circle_id))["this_week"] == week(21, 2)
    await log_both(23)

    await agree(circles_as, circle_id, MEMBER, False)
    assert await numbers(OWNER, circle_id) == HIDDEN | {"state": "pair_not_agreed"}
    await log_both(23)
    code = {"code": await new_code(circles_as, circle_id), "consent_version": 1}
    assert (await circles_as(ME, "POST", "/join", code)).status_code == 201
    await log_both(23)
    circle_clock(at(24, 15))
    for person in (OWNER, MEMBER, ME):
        assert await numbers(person, circle_id) == HIDDEN | {"state": "starting", "first_shown_on": "2026-12-25"}
    await log_both(24)
    circle_clock(at(25))
    # The 22nd, which the pair had seen already, and the 24th; the 23rd is lost to everyone.
    assert [(await numbers(person, circle_id))["this_week"] for person in (OWNER, MEMBER, ME)] == [
        week(21, 4), week(21, 4), week(21, 2, 24)]


@pytest.mark.asyncio
async def test_out_and_in_again_in_one_day_shows_no_part_of_it(
    numbers, circles_as, session_factory, circle_clock
) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1), (ME, 2)])
    await count_since_before(session_factory, circle_id)
    await add(session_factory, circle_id, {(21, 23): 5})
    circle_clock(at(24, 9))
    assert await _deliver(logged(MEMBER, at(24, 9))) == "ack"
    ref = await member_ref(session_factory, circle_id, ME)
    assert (await circles_as(OWNER, "DELETE", f"/{circle_id}/members/{ref}")).status_code == 204
    (removal,) = (await circles_as(OWNER, "GET", f"/{circle_id}/removals")).json()["items"]
    assert (await circles_as(OWNER, "DELETE", f"/{circle_id}/removals/{removal['id']}")).status_code == 204
    code = {"code": await new_code(circles_as, circle_id), "consent_version": 1}
    assert (await circles_as(ME, "POST", "/join", code)).status_code == 201
    assert await _deliver(logged(MEMBER, at(24, 10), at(24, 10))) == "ack"
    circle_clock(at(25))
    assert (await numbers(OWNER, circle_id))["state"] == "starting"
    assert await _deliver(logged(MEMBER, at(25))) == "ack"
    circle_clock(at(26))
    assert (await numbers(OWNER, circle_id))["this_week"] == week(21, 6)  # nothing from the 24th
    assert (await numbers(ME, circle_id))["this_week"] == week(21, 1, 25)
