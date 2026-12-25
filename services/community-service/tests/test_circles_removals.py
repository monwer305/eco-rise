"""An owner removing people from a circle, and letting them back (ADR 0013)."""

from __future__ import annotations

import asyncio
import json
import uuid

import httpx
import pytest

from app.circles import names
from app.circles.models import CircleMember, CircleRemoval
from app.services.user_data import export_user_data
from tests.test_circles_invites import CODE_ROUTES, ME, MEMBER, OWNER, new_code, outcome
from tests.test_circles_join import circle_locked, until_waiting
from tests.test_circles_membership import delete_person, make_circle, member_ref, members, rows_of

pytestmark = pytest.mark.usefixtures("circles_on")


async def _remove(call, session_factory, circle_id, person, owner=OWNER):
    ref = await member_ref(session_factory, circle_id, person)
    return await call(owner, "DELETE", f"/{circle_id}/members/{ref}")


@pytest.mark.asyncio
async def test_removed_until_the_owner_lifts_it(circles_as, session_factory) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1), (ME, 2)])
    code = await new_code(circles_as, circle_id)
    assert (await _remove(circles_as, session_factory, circle_id, ME)).status_code == 204
    assert await members(session_factory, circle_id) == {OWNER: "owner", MEMBER: "member"}
    assert not any(m.show_pair_totals for m in await rows_of(session_factory, CircleMember))

    page = (await circles_as(OWNER, "GET", f"/{circle_id}/removals")).json()
    (removal,) = page["items"]
    assert (page["total"], set(removal), removal["name_then"]) == (1, {"id", "name_then", "removed_at"}, "Zoe")
    for path, more in CODE_ROUTES:
        refused = await circles_as(ME, "POST", path, {"code": code, **more})
        wrong = await circles_as(ME, "POST", path, {"code": "0" * 16, **more})
        assert outcome(refused) == (404, "invite_not_found") and refused.content == wrong.content
    # Their export has the circle's name as they knew it, and not whether the owner saw theirs.
    assert (await circles_as(OWNER, "PATCH", f"/{circle_id}", {"name": "Renamed"})).status_code == 200
    async with session_factory() as session:
        (exported,) = (await export_user_data(session, ME))["circle_removals"]
    assert (set(exported), exported["circle_name"]) == ({"circle_name", "removed_at"}, "Family")

    other = await make_circle(session_factory, [(OWNER, 0)])  # the removal's id only works in its own circle
    lift = f"/removals/{removal['id']}"
    assert outcome(await circles_as(OWNER, "DELETE", f"/{other}{lift}")) == (404, "removal_not_found")
    assert (await circles_as(OWNER, "DELETE", f"/{circle_id}{lift}")).status_code == 204
    # Gone for the owner; kept without the name; and the person's export doesn't say it was lifted.
    assert outcome(await circles_as(OWNER, "DELETE", f"/{circle_id}{lift}")) == (404, "removal_not_found")
    assert (await circles_as(OWNER, "GET", f"/{circle_id}/removals")).json()["total"] == 0
    (row,) = await rows_of(session_factory, CircleRemoval)
    assert (row.user_id, row.name_then, row.lifted_at is not None) == (ME, None, True)
    async with session_factory() as session:
        assert (await export_user_data(session, ME))["circle_removals"] == [exported]
    assert (await circles_as(ME, "POST", "/invites/preview", {"code": code})).status_code == 200
    back = await circles_as(ME, "POST", "/join", {"code": code, "consent_version": 1})
    assert back.status_code == 201

    assert (await _remove(circles_as, session_factory, circle_id, ME)).status_code == 204  # again
    (again,) = await rows_of(session_factory, CircleRemoval)
    assert (again.circle_name, again.name_then, again.lifted_at) == ("Renamed", "Zoe", None)
    assert again.removed_at > row.removed_at
    assert (await circles_as(OWNER, "GET", f"/{circle_id}/removals")).json()["total"] == 1
    assert outcome(await circles_as(ME, "POST", "/join", {"code": code, "consent_version": 1})) == (404, "invite_not_found")


@pytest.mark.asyncio
async def test_who_may_remove_whom(circles_as, session_factory, auth_names) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1)])
    other = await make_circle(session_factory, [(OWNER, 0), (ME, 1)])
    foreign, mine = await member_ref(session_factory, other, ME), await member_ref(session_factory, circle_id, OWNER)
    ref = await member_ref(session_factory, circle_id, MEMBER)
    for caller, method, path, expected in (
        (OWNER, "DELETE", f"/members/{mine}", (409, "not_yourself")),
        (OWNER, "DELETE", f"/members/{foreign}", (404, "member_not_found")),
        *((who, method, path, expected) for who, expected in ((MEMBER, (403, "owner_only")), (ME, (404, "not_found")))
          for method, path in (("DELETE", f"/members/{ref}"), ("GET", "/removals"),
                               ("DELETE", f"/removals/{uuid.uuid4()}"))),
    ):
        assert outcome(await circles_as(caller, method, f"/{circle_id}{path}")) == expected, (caller, method, path)
    assert await rows_of(session_factory, CircleRemoval) == []

    names.clear_cache()
    auth_names.side_effect = httpx.ReadTimeout("slow")  # no name, but the removal still happens
    assert (await _remove(circles_as, session_factory, circle_id, MEMBER)).status_code == 204
    assert [r.name_then for r in await rows_of(session_factory, CircleRemoval)] == [None]


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["handover", "deletion"])
async def test_a_new_owner_doesnt_get_the_names(circles_as, session_factory, how) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1), (ME, 2)])
    await _remove(circles_as, session_factory, circle_id, ME)
    if how == "handover":
        heir = await member_ref(session_factory, circle_id, MEMBER)
        await circles_as(OWNER, "POST", f"/{circle_id}/leave", {"successor_id": heir})
    else:
        await delete_person(session_factory, OWNER)
    (removal,) = (await circles_as(MEMBER, "GET", f"/{circle_id}/removals")).json()["items"]
    assert removal["name_then"] is None and removal["removed_at"]


@pytest.mark.asyncio
async def test_removed_while_joining_waits(circles_as, session_factory) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0)])
    code = await new_code(circles_as, circle_id)
    joining = circles_as(ME, "POST", "/join", {"code": code, "consent_version": 1})
    async with circle_locked(session_factory, circle_id, joining) as (session, (joined,)):
        session.add(CircleRemoval(circle_id=circle_id, circle_name="x", user_id=ME))
        await session.flush()
    assert outcome(await joined) == (404, "invite_not_found")


@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["removal", "deletion"])
async def test_removing_someone_whose_account_is_being_deleted(circles_as, session_factory, first) -> None:
    """Whichever gets the circle's lock first, no row with their id or name survives."""
    circle_id = await make_circle(session_factory, [(OWNER, 0), (ME, 1)])
    calls = {"removal": _remove(circles_as, session_factory, circle_id, ME),
             "deletion": delete_person(session_factory, ME)}
    async with circle_locked(session_factory, circle_id, calls.pop(first)) as (_, (ahead,)):
        behind = asyncio.ensure_future(next(iter(calls.values())))
        await until_waiting(session_factory, 2)
    removed, deleted = (await ahead, await behind) if first == "removal" else (await behind, await ahead)
    if first == "removal":
        assert (removed.status_code, deleted) == (204, 0)
    else:
        assert (outcome(removed), deleted) == ((404, "member_not_found"), 1)
    assert await members(session_factory, circle_id) == {OWNER: "owner"}
    assert await rows_of(session_factory, CircleRemoval) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["lift", "deletion"])
async def test_lifting_while_the_account_is_deleted(circles_as, session_factory, first) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (ME, 1)])
    await _remove(circles_as, session_factory, circle_id, ME)
    (removal,) = await rows_of(session_factory, CircleRemoval)
    calls = {"lift": circles_as(OWNER, "DELETE", f"/{circle_id}/removals/{removal.id}"),
             "deletion": delete_person(session_factory, ME)}
    async with circle_locked(session_factory, circle_id, calls.pop(first)) as (_, (ahead,)):
        behind = asyncio.ensure_future(next(iter(calls.values())))
        await until_waiting(session_factory, 2)
    lifted = await (ahead if first == "lift" else behind)
    await asyncio.gather(ahead, behind)
    assert lifted.status_code == (204 if first == "lift" else 404)
    assert await rows_of(session_factory, CircleRemoval) == []


@pytest.mark.asyncio
async def test_removed_people_and_owners_deleted_at_once(circles_as, session_factory) -> None:
    """Deletions meet in circles one was removed from too: no deadlock, nothing left."""
    for _ in range(8):
        a, b, c = (uuid.uuid4() for _ in range(3))
        for owner, gone in ((a, b), (b, a)) * 2:
            circle_id = await make_circle(session_factory, [(owner, 0), (c, 1), (gone, 2)])
            await _remove(circles_as, session_factory, circle_id, gone, owner)
            await make_circle(session_factory, [(owner, 0), (gone, 1)])
        await asyncio.wait_for(asyncio.gather(*(delete_person(session_factory, p) for p in (a, b))), timeout=20)
        left = {str(r.user_id) for r in await rows_of(session_factory, CircleRemoval)}
        assert not left & {str(a), str(b)}, json.dumps(sorted(left))
