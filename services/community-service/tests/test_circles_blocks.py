"""Blocking someone: neither sees the other's name in any circle any more (ADR 0013)."""

from __future__ import annotations

import asyncio
import uuid

import httpx
import pytest

from app.circles.models import CircleRemoval, UserBlock
from app.services.user_data import export_user_data
from tests.test_circles_invites import CODE_ROUTES, ME, MEMBER, OWNER, new_code, outcome
from tests.test_circles_join import assert_locked_in_id_order, circle_locked, until_waiting
from tests.test_circles_membership import delete_person, make_circle, member_ref, members, rows_of, take_everyone_out

pytestmark = pytest.mark.usefixtures("circles_on")


async def _block(call, session_factory, circle_id, blocker, blocked):
    ref = await member_ref(session_factory, circle_id, blocked)
    return await call(blocker, "POST", f"/{circle_id}/members/{ref}/block")


async def _names(call, session_factory, circle_id, viewer) -> dict[uuid.UUID, str | None]:
    refs = {await member_ref(session_factory, circle_id, p): p for p in await members(session_factory, circle_id)}
    page = (await call(viewer, "GET", f"/{circle_id}/members")).json()
    return {refs[item["id"]]: item["name"] for item in page["items"]}


@pytest.mark.asyncio
async def test_a_block_hides_both_names_everywhere(circles_as, session_factory) -> None:
    here, there = [await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1), (ME, 2)]) for _ in range(2)]
    for _ in range(2):  # again is a no-op
        assert (await _block(circles_as, session_factory, here, ME, MEMBER)).status_code == 204
    for circle_id in (here, there):
        seen = {v: await _names(circles_as, session_factory, circle_id, v) for v in (ME, MEMBER, OWNER)}
        assert seen == {
            ME: {OWNER: "Zoe", MEMBER: None, ME: "Zoe"},
            MEMBER: {OWNER: "Zoe", MEMBER: "Zoe", ME: None},
            OWNER: {OWNER: "Zoe", MEMBER: "Zoe", ME: "Zoe"},
        }
        assert len(await members(session_factory, circle_id)) == 3

    page = (await circles_as(ME, "GET", "/blocks")).json()
    (mine,) = page["items"]
    assert (page["total"], set(mine), mine["name_then"]) == (1, {"id", "name_then", "created_at"}, "Zoe")
    assert (await circles_as(MEMBER, "GET", "/blocks")).json()["items"] == []  # not told
    async with session_factory() as session:
        exports = [(await export_user_data(session, p))["circle_blocks"] for p in (ME, MEMBER)]
    assert [set(row) for row in exports[0]] == [{"created_at"}] and exports[1] == []

    # Blocking back, the name isn't one they still see.
    assert (await _block(circles_as, session_factory, here, MEMBER, ME)).status_code == 204
    assert (await circles_as(MEMBER, "GET", "/blocks")).json()["items"][0]["name_then"] is None
    assert outcome(await circles_as(MEMBER, "DELETE", f"/blocks/{mine['id']}")) == (404, "block_not_found")
    for person in (ME, MEMBER):
        (own,) = (await circles_as(person, "GET", "/blocks")).json()["items"]
        assert (await circles_as(person, "DELETE", f"/blocks/{own['id']}")).status_code == 204
    assert (await _names(circles_as, session_factory, here, ME))[MEMBER] == "Zoe"


@pytest.mark.asyncio
async def test_who_may_block_whom(circles_as, session_factory, auth_names) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1)])
    other = await make_circle(session_factory, [(ME, 0)])
    foreign = await member_ref(session_factory, other, ME)
    assert outcome(await _block(circles_as, session_factory, circle_id, MEMBER, MEMBER)) == (409, "not_yourself")
    assert outcome(await _block(circles_as, session_factory, circle_id, ME, MEMBER)) == (404, "not_found")
    stranger = await circles_as(MEMBER, "POST", f"/{circle_id}/members/{foreign}/block")
    assert outcome(stranger) == (404, "member_not_found")
    auth_names.side_effect = httpx.ReadTimeout("slow")
    assert (await _block(circles_as, session_factory, circle_id, MEMBER, OWNER)).status_code == 204
    assert [b.name_then for b in await rows_of(session_factory, UserBlock)] == [None]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("blocker", "blocked", "refused"), [(OWNER, ME, True), (ME, OWNER, True), (MEMBER, ME, False), (ME, MEMBER, False)]
)
async def test_only_a_block_with_the_owner_closes_the_door(
    circles_as, session_factory, blocker, blocked, refused
) -> None:
    shared = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1), (ME, 2)])
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1)])
    codes = {c: await new_code(circles_as, c) for c in (shared, circle_id)}
    await _block(circles_as, session_factory, shared, blocker, blocked)
    for path, more in CODE_ROUTES:
        answer = await circles_as(ME, "POST", path, {"code": codes[circle_id], **more})
        wrong = await circles_as(ME, "POST", path, {"code": "0" * 16, **more})
        assert (answer.content == wrong.content, answer.is_success) == (refused, not refused)
    # Where they are both in already, nothing is refused; the owner's name is hidden, though.
    preview = await circles_as(ME, "POST", "/invites/preview", {"code": codes[shared]})
    assert preview.json()["already_member"] and preview.json()["owner_name"] == (None if refused else "Zoe")
    assert (await circles_as(ME, "POST", "/join", {"code": codes[shared], "consent_version": 1})).status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["block", "deletion"])
async def test_blocking_someone_whose_account_is_being_deleted(circles_as, session_factory, first) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (ME, 1)])
    calls = {"block": _block(circles_as, session_factory, circle_id, OWNER, ME),
             "deletion": delete_person(session_factory, ME)}
    async with circle_locked(session_factory, circle_id, calls.pop(first)) as (_, (ahead,)):
        behind = asyncio.ensure_future(next(iter(calls.values())))
        await until_waiting(session_factory, 2)
    blocked = await (ahead if first == "block" else behind)
    await asyncio.gather(ahead, behind)
    assert blocked.status_code == (204 if first == "block" else 404)
    assert await rows_of(session_factory, UserBlock) == []


@pytest.mark.asyncio
async def test_two_people_who_blocked_each_other_deleted_at_once(circles_as, session_factory) -> None:
    """They share no circle any more, so no circle's lock keeps the two apart."""
    for _ in range(8):
        a, b, others = uuid.uuid4(), uuid.uuid4(), [uuid.uuid4() for _ in range(3)]
        circle_id = await make_circle(session_factory, [(OWNER, 0), *((p, 1) for p in (a, b, *others))])
        for pair in ((a, b), (b, a), *((o, p) for o in others for p in (a, b))):
            await _block(circles_as, session_factory, circle_id, *pair)
        await take_everyone_out(session_factory)
        await asyncio.wait_for(asyncio.gather(*(delete_person(session_factory, p) for p in (a, b))), timeout=20)
        assert await rows_of(session_factory, UserBlock) == [] == await rows_of(session_factory, CircleRemoval)


@pytest.mark.asyncio
async def test_a_deletion_locks_blocks_in_id_order(session_factory) -> None:
    rows = [UserBlock(id=uuid.UUID(int=n), blocker_user_id=x, blocked_user_id=y)
            for n, (x, y) in ((3, (ME, OWNER)), (2, (OWNER, ME)), (1, (ME, MEMBER)))]
    await assert_locked_in_id_order(session_factory, UserBlock, rows, ME)
