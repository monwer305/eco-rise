"""When a circle starts and stops counting (ADR 0013, "Small circles and differencing")."""

from __future__ import annotations

import asyncio
import datetime as dt
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select, text, update

from app.circles import counting
from app.circles.models import Circle, CircleWeekTotal
from tests.test_circles_invites import ME, MEMBER, OWNER, new_code, outcome
from tests.test_circles_join import circle_locked
from tests.test_circles_membership import make_circle, member_ref, rows_of

pytestmark = pytest.mark.usefixtures("circles_on")

MIDNIGHT = dt.datetime(2026, 12, 25, 23, 0, tzinfo=dt.UTC)  # in Berlin, half an hour after circle_clock
BEFORE = dt.datetime(2026, 12, 9, 23, 0, tzinfo=dt.UTC)
TODAY = dt.date(2026, 12, 25)
MIGRATION = Path(__file__).resolve().parent.parent / "db/migrations/V14__circle_week_totals.sql"


async def since(session_factory, circle_id) -> dt.datetime | None:
    async with session_factory() as session:
        return await session.scalar(select(Circle.counting_since).where(Circle.id == circle_id))


async def start_counting(session_factory, circle_id) -> None:
    """As if it had counted since BEFORE, with rows for yesterday and today."""
    async with session_factory() as session:
        await session.execute(update(Circle).where(Circle.id == circle_id).values(counting_since=BEFORE))
        session.add_all(CircleWeekTotal(circle_id=circle_id, week_start=dt.date(2026, 12, 21), logs=4,
                                        added_on=TODAY - dt.timedelta(days=n)) for n in (0, 1))
        await session.commit()


async def days(session_factory) -> list[dt.date]:
    return sorted(row.added_on for row in await rows_of(session_factory, CircleWeekTotal))


async def agree(call, circle_id, person, show=True):
    return await call(person, "PUT", f"/{circle_id}/pair-totals", {"show": show})


@pytest.mark.asyncio
async def test_the_third_member_starts_it_and_losing_one_stops_it(circles_as, session_factory, circle_clock) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1)])
    code = {"code": await new_code(circles_as, circle_id), "consent_version": 1}
    assert await since(session_factory, circle_id) is None
    assert (await circles_as(ME, "POST", "/join", code)).status_code == 201
    assert await since(session_factory, circle_id) == MIDNIGHT

    await start_counting(session_factory, circle_id)
    assert (await circles_as(uuid.uuid4(), "POST", "/join", code)).status_code == 201
    ref = await member_ref(session_factory, circle_id, ME)
    assert (await circles_as(OWNER, "DELETE", f"/{circle_id}/members/{ref}")).status_code == 204
    # Four, then three: it goes on from where it started.
    assert await since(session_factory, circle_id) == BEFORE and len(await days(session_factory)) == 2
    assert (await circles_as(MEMBER, "POST", f"/{circle_id}/leave")).status_code == 204
    assert await since(session_factory, circle_id) is None
    assert await days(session_factory) == [TODAY - dt.timedelta(days=1)]  # today's never showed


@pytest.mark.asyncio
async def test_a_pair_counts_while_both_agree(circles_as, session_factory, circle_clock) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1)])
    assert (await agree(circles_as, circle_id, MEMBER, False)).json()["show_pair_totals"] is False
    alone = await agree(circles_as, circle_id, OWNER, False), await agree(circles_as, circle_id, OWNER)
    assert await since(session_factory, circle_id) is None
    assert (await agree(circles_as, circle_id, MEMBER)).status_code == 200
    assert await since(session_factory, circle_id) == MIDNIGHT
    both = await agree(circles_as, circle_id, OWNER)
    assert both.json() == alone[1].json() and both.json()["show_pair_totals"] is True  # nothing about the other

    await start_counting(session_factory, circle_id)
    await agree(circles_as, circle_id, OWNER)  # again: no new start
    assert await since(session_factory, circle_id) == BEFORE
    withdrawn = await agree(circles_as, circle_id, OWNER, False)
    assert withdrawn.json() == alone[0].json()
    assert await since(session_factory, circle_id) is None
    assert await days(session_factory) == [TODAY - dt.timedelta(days=1)]
    await agree(circles_as, circle_id, OWNER)
    assert await since(session_factory, circle_id) == MIDNIGHT

    await count_since_before(session_factory, circle_id)
    code = {"code": await new_code(circles_as, circle_id), "consent_version": 1}
    assert (await circles_as(ME, "POST", "/join", code)).json()["show_pair_totals"] is False
    assert await since(session_factory, circle_id) == BEFORE  # a third member: goes on without agreement
    assert outcome(await agree(circles_as, circle_id, OWNER)) == (409, "not_a_pair")
    assert (await circles_as(OWNER, "GET", f"/{circle_id}")).json()["show_pair_totals"] is False


async def count_since_before(session_factory, circle_id) -> None:
    async with session_factory() as session:
        await session.execute(update(Circle).where(Circle.id == circle_id).values(counting_since=BEFORE))
        await session.commit()


@pytest.mark.asyncio
async def test_who_cant_agree(circles_as, session_factory) -> None:
    alone = await make_circle(session_factory, [(OWNER, 0)])
    assert outcome(await agree(circles_as, alone, OWNER)) == (409, "not_a_pair")
    outside, unknown = await agree(circles_as, alone, ME), await agree(circles_as, uuid.uuid4(), ME)
    assert outcome(outside) == (404, "not_found") and outside.content == unknown.content
    for show in ("yes", 1, None):
        assert outcome(await agree(circles_as, alone, OWNER, show)) == (422, "validation_error")


@pytest.mark.asyncio
async def test_the_time_is_read_after_waiting_for_the_circle(circles_as, session_factory, circle_clock) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1)])
    await agree(circles_as, circle_id, MEMBER, False)  # the owner has agreed
    async with circle_locked(session_factory, circle_id, agree(circles_as, circle_id, MEMBER)) as (_, (agreeing,)):
        circle_clock(MIDNIGHT)  # the day turned while it waited
    assert (await asyncio.wait_for(agreeing, 10)).status_code == 200
    assert await since(session_factory, circle_id) == MIDNIGHT + dt.timedelta(days=1)


@pytest.mark.asyncio
async def test_backfill_starts_circles_that_have_three(session_factory) -> None:
    backfill = MIGRATION.read_text().split("UPDATE circles c")[1]
    ids = [await make_circle(session_factory, [(uuid.uuid4(), n) for n in range(size)]) for size in (3, 2, 3)]
    async with session_factory() as session:
        await session.execute(update(Circle).where(Circle.id == ids[2]).values(time_zone="Mars/Olympus"))
        await session.execute(text("UPDATE circles c" + backfill))
        now = await session.scalar(text("SELECT now()"))
        await session.commit()
    assert [await since(session_factory, c) for c in ids] == [counting.next_midnight(now, "Europe/Berlin"), None, None]
