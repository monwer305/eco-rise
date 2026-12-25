"""Joining a circle with a code (ADR 0013)."""

from __future__ import annotations

import asyncio
import datetime as dt
import uuid
from contextlib import asynccontextmanager

import httpx
import pytest
from sqlalchemy import select, text, update

from app.circles import invites
from app.circles.membership import lock_circle
from app.circles.models import Circle, CircleMember
from tests.test_circles_invites import ME, MEMBER, OWNER, new_code, outcome
from tests.test_circles_membership import delete_person, make_circle, members

pytestmark = pytest.mark.usefixtures("circles_on")


async def _join(call, person, code):
    return await call(person, "POST", "/join", {"code": code, "consent_version": 1})


async def until_waiting(session_factory, calls: int) -> None:
    """Return once this many calls are stuck on a lock in the database."""
    stuck = text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'")
    async with session_factory() as session, asyncio.timeout(10):
        while await session.scalar(stuck) < calls:
            await session.rollback()  # pg_stat_activity is a snapshot per transaction
            await asyncio.sleep(0.01)


@asynccontextmanager
async def circle_locked(session_factory, circle_id, *waiting):
    """Hold the circle's lock until every call in ``waiting`` is stuck on it; yields the session
    to change things in, then commits."""
    async with session_factory() as session:
        await lock_circle(session, circle_id)
        tasks = [asyncio.ensure_future(w) for w in waiting]
        await until_waiting(session_factory, len(tasks))
        yield session, tasks
        await session.commit()


async def assert_locked_in_id_order(session_factory, model, rows: list, person: uuid.UUID) -> None:
    """Deleting ``person`` locks ``rows`` (all about them, stored highest id first) lowest id first:
    stuck on that one, it holds none of the others, so two deletions can't wait for each other."""
    async with session_factory() as session:
        for row in rows:
            session.add(row)
            await session.flush()
        await session.commit()
    ids = sorted(row.id for row in rows)
    async with session_factory() as holder, session_factory() as other:
        await holder.execute(select(model.id).where(model.id == ids[0]).with_for_update())
        deleting = asyncio.ensure_future(delete_person(session_factory, person))
        await until_waiting(session_factory, 1)
        free = (await other.scalars(select(model.id).with_for_update(skip_locked=True))).all()
        await other.rollback()
        await holder.rollback()
        await deleting
    assert sorted(free) == ids[1:]


@pytest.mark.asyncio
async def test_join_once(circles_as, session_factory) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1)])
    code = await new_code(circles_as, circle_id)
    joined = await _join(circles_as, ME, code.lower())
    assert (joined.status_code, joined.json()["my_role"], joined.json()["member_count"]) == (201, "member", 3)
    assert await members(session_factory, circle_id) == {OWNER: "owner", MEMBER: "member", ME: "member"}

    async def rows() -> list[tuple]:
        async with session_factory() as session:
            found = await session.execute(text("SELECT * FROM circle_members ORDER BY id"))
            return [tuple(r) for r in found]

    assert not any(row[-1] for row in await rows())  # the pair's agreement ended
    async with session_factory() as session:
        await session.execute(update(CircleMember).values(show_pair_totals=True, consent_version=0))
        await session.commit()
    before = await rows()
    again = await _join(circles_as, ME, code)
    unchanged = joined.json() | {"show_pair_totals": True}
    assert (again.status_code, again.json()) == (200, unchanged) and await rows() == before

@pytest.mark.asyncio
async def test_join_refusals(circles_as, session_factory, auth_names) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0)])
    code = await new_code(circles_as, circle_id)
    outdated = await circles_as(ME, "POST", "/join", {"code": code, "consent_version": 2})
    assert outcome(outdated) == (409, "consent_outdated")
    everyone, auth_names.side_effect = auth_names.side_effect, [httpx.Response(200, json={"items": []})]
    assert outcome(await _join(circles_as, ME, code)) == (409, "display_name_required")
    auth_names.side_effect = everyone
    for _ in range(10):
        await make_circle(session_factory, [(MEMBER, 0), (ME, 1)])
    assert outcome(await _join(circles_as, ME, code)) == (409, "too_many_circles")
    await delete_person(session_factory, ME)
    assert outcome(await _join(circles_as, ME, code)) == (401, "unauthorized")
    assert await members(session_factory, circle_id) == {OWNER: "owner"}


@pytest.mark.asyncio
async def test_the_50th_member_is_the_last(circles_as, session_factory) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), *((uuid.uuid4(), 1) for _ in range(46))])
    code = await new_code(circles_as, circle_id)
    answers = await asyncio.gather(*(_join(circles_as, uuid.uuid4(), code) for _ in range(12)))
    assert sorted(a.status_code for a in answers) == [201] * 3 + [409] * 9
    assert {outcome(a) for a in answers if a.status_code == 409} == {(409, "circle_full")}
    assert len(await members(session_factory, circle_id)) == 50


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["replaced", "expired", "closed"])
async def test_an_invite_that_ends_while_joining_waits(circles_as, session_factory, change) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0)])
    code = await new_code(circles_as, circle_id)
    async with circle_locked(session_factory, circle_id, _join(circles_as, ME, code)) as (session, (joining,)):
        if change == "replaced":
            await invites.replace_invite(session, circle_id)
        elif change == "expired":
            a_minute_ago = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1)  # not "now": a clock can be set back
            await session.execute(update(Circle).values(invite_expires_at=a_minute_ago))
        else:
            await session.delete(await session.get(Circle, circle_id))
    assert outcome(await joining) == (404, "invite_not_found")
    assert ME not in await members(session_factory, circle_id)


@pytest.mark.asyncio
async def test_joining_while_my_account_is_deleted(circles_as, session_factory) -> None:
    """The deletion starts once the join is under way: it must wait, then find the membership."""
    circle_id = await make_circle(session_factory, [(OWNER, 0)])
    code = await new_code(circles_as, circle_id)
    async with circle_locked(session_factory, circle_id, _join(circles_as, ME, code)) as (_, (joining,)):
        deleting = asyncio.ensure_future(delete_person(session_factory, ME))
        await until_waiting(session_factory, 2)
    assert ((await joining).status_code, await deleting) == (201, 1)
    assert await members(session_factory, circle_id) == {OWNER: "owner"}


@pytest.mark.asyncio
async def test_joining_while_the_only_owner_is_deleted(circles_as, session_factory) -> None:
    for _ in range(10):
        me, owner = uuid.uuid4(), uuid.uuid4()
        circle_id = await make_circle(session_factory, [(owner, 0)])
        code = await new_code(circles_as, circle_id, owner)
        answer, _ = await asyncio.gather(_join(circles_as, me, code), delete_person(session_factory, owner))
        expected = {201: {me: "owner"}, 404: {}}
        assert await members(session_factory, circle_id) == expected[answer.status_code]


@pytest.mark.asyncio
async def test_one_person_joining_twice_at_once(circles_as, session_factory) -> None:
    for _ in range(5):
        me = uuid.uuid4()
        first, second = [await make_circle(session_factory, [(OWNER, 0)]) for _ in range(2)]
        codes = [await new_code(circles_as, c) for c in (first, second)]
        # A double tap: one membership.
        answers = await asyncio.gather(*(_join(circles_as, me, codes[0]) for _ in range(2)))
        assert sorted(a.status_code for a in answers) == [200, 201]
        assert await members(session_factory, first) == {OWNER: "owner", me: "member"}
        # The 10th circle, twice: only one fits.
        for _ in range(8):
            await make_circle(session_factory, [(OWNER, 0), (me, 1)])
        third = await make_circle(session_factory, [(OWNER, 0)])
        codes[0] = await new_code(circles_as, third)
        answers = await asyncio.gather(*(_join(circles_as, me, code) for code in codes))
        assert sorted(a.status_code for a in answers) == [201, 409]
        assert {outcome(a) for a in answers if a.status_code == 409} == {(409, "too_many_circles")}
