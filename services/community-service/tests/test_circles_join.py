"""Joining a circle with a code (ADR 0013)."""

from __future__ import annotations

import asyncio
import datetime as dt
import uuid
from contextlib import asynccontextmanager

import httpx
import pytest
from sqlalchemy import text, update

from app.circles import invites
from app.circles.membership import lock_circle
from app.circles.models import Circle, CircleMember
from tests.test_circles_invites import ME, MEMBER, OWNER, new_code, outcome
from tests.test_circles_membership import delete_person, make_circle, members

pytestmark = pytest.mark.usefixtures("circles_on")


async def _join(call, person, code):
    return await call(person, "POST", "/join", {"code": code, "consent_version": 1})


@asynccontextmanager
async def circle_locked(session_factory, circle_id, *waiting):
    """Hold the circle's lock until every call in ``waiting`` is stuck on it; yields the session
    to change things in, then commits."""
    async with session_factory() as session:
        await lock_circle(session, circle_id)
        tasks = [asyncio.ensure_future(w) for w in waiting]
        async with session_factory() as other:
            stuck = text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                         "AND wait_event_type = 'Lock'")
            async with asyncio.timeout(10):
                while await other.scalar(stuck) < len(tasks):
                    await other.rollback()  # pg_stat_activity is a snapshot per transaction
                    await asyncio.sleep(0.01)
        yield session, tasks
        await session.commit()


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
    assert (again.status_code, again.json()) == (200, joined.json()) and await rows() == before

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
            await session.execute(update(Circle).values(invite_expires_at=dt.datetime.now(dt.UTC)))
        else:
            await session.delete(await session.get(Circle, circle_id))
    assert outcome(await joining) == (404, "invite_not_found")
    assert ME not in await members(session_factory, circle_id)


@pytest.mark.asyncio
async def test_joining_while_an_account_is_deleted(circles_as, session_factory) -> None:
    """The joiner's own account, then the only owner's: never a ghost member or an ownerless circle."""
    for _ in range(10):
        me, owner = uuid.uuid4(), uuid.uuid4()
        circle_id = await make_circle(session_factory, [(owner, 0)])
        code = await new_code(circles_as, circle_id, owner)
        answer, _ = await asyncio.gather(_join(circles_as, me, code), delete_person(session_factory, me))
        assert answer.status_code in (201, 401)
        assert await members(session_factory, circle_id) == {owner: "owner"}
        other = uuid.uuid4()
        answer, _ = await asyncio.gather(_join(circles_as, other, code), delete_person(session_factory, owner))
        expected = {201: {other: "owner"}, 404: {}}
        assert await members(session_factory, circle_id) == expected[answer.status_code]
