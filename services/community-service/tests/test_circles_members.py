"""The member list, leaving, handing over, renaming and closing a circle (ADR 0013)."""

from __future__ import annotations

import asyncio
import uuid

import httpx
import pytest
from sqlalchemy import select

from app.circles import names
from app.circles.membership import lock_circle
from app.circles.models import Circle, CircleMember
from tests.test_circles_invites import ME, MEMBER, OWNER, new_code, outcome
from tests.test_circles_membership import delete_person, make_circle, members

pytestmark = pytest.mark.usefixtures("circles_on")


async def _refs(session_factory, circle_id) -> dict[uuid.UUID, str]:
    async with session_factory() as session:
        rows = await session.execute(
            select(CircleMember.user_id, CircleMember.id).where(CircleMember.circle_id == circle_id)
        )
        return {row.user_id: str(row.id) for row in rows}


async def _leave(call, person, circle_id, successor=None):
    return await call(person, "POST", f"/{circle_id}/leave", {"successor_id": successor} if successor else None)


@pytest.mark.asyncio
async def test_member_list(circles_as, session_factory, auth_names) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 5), (MEMBER, 0), (ME, 1)])
    refs = await _refs(session_factory, circle_id)
    named = [{"id": str(u), "name": n} for u, n in ((OWNER, "Ann"), (ME, "Bo"))]
    auth_names.side_effect = [httpx.Response(200, json={"items": named}), httpx.ReadTimeout("slow")]
    page = await circles_as(ME, "GET", f"/{circle_id}/members")
    assert page.json() == {"total": 3, "limit": 50, "offset": 0, "items": [
        {"id": refs[MEMBER], "name": None, "role": "member", "is_me": False},
        {"id": refs[ME], "name": "Bo", "role": "member", "is_me": True},
        {"id": refs[OWNER], "name": "Ann", "role": "owner", "is_me": False},
    ]}
    names.clear_cache()
    down = await circles_as(ME, "GET", f"/{circle_id}/members?limit=1&offset=2")
    assert down.status_code == 200 and down.json()["total"] == 3
    assert down.json()["items"] == [{"id": refs[OWNER], "name": None, "role": "owner", "is_me": False}]


@pytest.mark.asyncio
async def test_outsiders_and_members_cant_do_what_owners_do(circles_as, session_factory) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1)])
    for method, path, body, as_member in (
        ("PATCH", "", {"name": "Mine"}, (403, "owner_only")),
        ("DELETE", "", None, (403, "owner_only")),
        ("GET", "/members", None, None),
        ("POST", "/leave", None, None),
    ):
        async with session_factory() as session, asyncio.timeout(10):
            await lock_circle(session, circle_id)  # refused without waiting for the circle's lock
            outside = await circles_as(ME, method, f"/{circle_id}{path}", body)
        unknown = await circles_as(ME, method, f"/{uuid.uuid4()}{path}", body)
        assert outcome(outside) == (404, "not_found") and outside.content == unknown.content, (method, path)
        if as_member:
            assert outcome(await circles_as(MEMBER, method, f"/{circle_id}{path}", body)) == as_member
    assert await members(session_factory, circle_id) == {OWNER: "owner", MEMBER: "member"}


@pytest.mark.asyncio
async def test_rename_and_close(circles_as, session_factory) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1)])
    renamed = await circles_as(OWNER, "PATCH", f"/{circle_id}", {"name": " Our street "})
    assert (renamed.status_code, renamed.json()["name"]) == (200, "Our street")
    for bad in ({"name": "\u200b"}, {"name": None}, {}, {"name": "x", "time_zone": "UTC"}):
        assert outcome(await circles_as(OWNER, "PATCH", f"/{circle_id}", bad)) == (422, "validation_error")
    assert (await circles_as(MEMBER, "GET", f"/{circle_id}")).json()["name"] == "Our street"
    assert (await circles_as(OWNER, "DELETE", f"/{circle_id}")).status_code == 204
    assert await members(session_factory, circle_id) == {}
    assert outcome(await circles_as(OWNER, "DELETE", f"/{circle_id}")) == (404, "not_found")


@pytest.mark.asyncio
async def test_leaving_and_handing_over(circles_as, session_factory) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1), (ME, 2)])
    for _ in range(3):  # MEMBER owns three already, which doesn't stop a handover
        elsewhere = await make_circle(session_factory, [(MEMBER, 0)])
    refs, code = await _refs(session_factory, circle_id), await new_code(circles_as, circle_id)
    assert (await _leave(circles_as, ME, circle_id)).status_code == 204  # a plain member just leaves
    async with session_factory() as session:
        assert (await session.get(Circle, circle_id)).invite_hash is not None
        assert not any(await session.scalars(
            select(CircleMember.show_pair_totals).where(CircleMember.circle_id == circle_id)))

    assert outcome(await _leave(circles_as, OWNER, circle_id)) == (409, "successor_required")
    foreign = (await _refs(session_factory, elsewhere))[MEMBER]
    for wrong in (refs[ME], refs[OWNER], foreign, str(uuid.uuid4())):  # left, myself, another circle's, unknown
        assert outcome(await _leave(circles_as, OWNER, circle_id, wrong)) == (404, "successor_not_found")
    assert (await _leave(circles_as, OWNER, circle_id, refs[MEMBER])).status_code == 204
    assert await members(session_factory, circle_id) == {MEMBER: "owner"}
    join = await circles_as(ME, "POST", "/join", {"code": code, "consent_version": 1})
    assert outcome(join) == (404, "invite_not_found")  # the old owner's invite ended

    # Alone, but naming someone who isn't there: told so, rather than the circle closing.
    assert outcome(await _leave(circles_as, MEMBER, circle_id, refs[ME])) == (404, "successor_not_found")
    assert (await _leave(circles_as, MEMBER, circle_id)).status_code == 204
    assert await members(session_factory, circle_id) == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["leaves", "is deleted"])
@pytest.mark.parametrize("others", [0, 1])
async def test_owner_hands_over_to_someone_who_is_going_too(circles_as, session_factory, how, others) -> None:
    seen = set()
    for n in range(12):
        owner, heir, rest = uuid.uuid4(), uuid.uuid4(), [uuid.uuid4() for _ in range(others)]
        circle_id = await make_circle(session_factory, [(owner, 0), (heir, 1), *((r, 2) for r in rest)])
        ref = (await _refs(session_factory, circle_id))[heir]
        going = _leave(circles_as, heir, circle_id) if how == "leaves" else delete_person(session_factory, heir)

        async def after(delay: float, call):
            await asyncio.sleep(delay)
            return await call

        head_start = (n - 6) * 0.015  # from the owner well ahead, through a tie, to the heir well ahead
        handover, gone = await asyncio.wait_for(asyncio.gather(
            after(max(head_start, 0), _leave(circles_as, owner, circle_id, ref)), after(max(-head_start, 0), going)
        ), timeout=20)
        left = await members(session_factory, circle_id)
        kept = dict.fromkeys(rest, "member")
        if handover.status_code == 404:  # the heir went first: the owner is still there, and still owner
            assert left == {owner: "owner", **kept}
        elif how == "leaves" and others:  # the heir became owner first, so can't just leave
            assert outcome(gone) == (409, "successor_required") and left == {heir: "owner", **kept}
        else:
            assert left == dict.fromkeys(rest, "owner")
        seen.add(handover.status_code)
    assert seen == {204, 404}  # both orders happened


@pytest.mark.asyncio
async def test_two_leaves_at_once(circles_as, session_factory) -> None:
    for _ in range(10):
        owner, a, b = (uuid.uuid4() for _ in range(3))
        circle_id = await make_circle(session_factory, [(owner, 0), (a, 1), (b, 2)])
        answers = await asyncio.gather(*(_leave(circles_as, p, circle_id) for p in (a, b)))
        assert [r.status_code for r in answers] == [204, 204]
        assert await members(session_factory, circle_id) == {owner: "owner"}
        # The same person twice (a double tap): one leaves, the other finds nothing to leave.
        twice = await asyncio.gather(*(_leave(circles_as, owner, circle_id) for _ in range(2)))
        assert sorted(r.status_code for r in twice) == [204, 404]
