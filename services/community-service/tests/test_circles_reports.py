"""Reporting a circle or one of its members to the operators (ADR 0013)."""

from __future__ import annotations

import asyncio
import logging
import uuid

import pytest

from app.circles.models import CircleReport
from app.services.user_data import export_user_data
from tests.test_circles_invites import ME, MEMBER, OWNER, outcome
from tests.test_circles_join import assert_locked_in_id_order, circle_locked, until_waiting
from tests.test_circles_membership import delete_person, make_circle, member_ref, rows_of, take_everyone_out

pytestmark = pytest.mark.usefixtures("circles_on")


async def report(call, circle_id, reporter, member_id=None, reason="harassment"):
    body = {"reason": reason} | ({"member_id": member_id} if member_id else {})
    return await call(reporter, "POST", f"/{circle_id}/reports", body)


@pytest.mark.asyncio
async def test_reports_are_kept_once_and_told_to_nobody(circles_as, session_factory, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1), (ME, 2)])
    ref = await member_ref(session_factory, circle_id, MEMBER)
    first = await report(circles_as, circle_id, ME, ref)
    again = await asyncio.gather(*(report(circles_as, circle_id, ME, ref, "spam") for _ in range(4)))
    assert {(r.status_code, r.content) for r in (first, *again)} == {(204, b"")}
    assert (await report(circles_as, circle_id, ME)).status_code == 204  # the circle itself
    assert (await report(circles_as, circle_id, OWNER, ref)).status_code == 204  # someone else's own
    rows = {(str(r.target_ref), r.reporter_user_id, r.reported_user_id, r.reason, r.circle_name)
            for r in await rows_of(session_factory, CircleReport)}
    assert rows == {(ref, ME, MEMBER, "harassment", "Family"), (str(circle_id), ME, None, "harassment", "Family"),
                    (ref, OWNER, MEMBER, "harassment", "Family")}

    async with session_factory() as session:
        exports = {p: (await export_user_data(session, p))["circle_reports"] for p in (ME, MEMBER)}
    assert [set(row) for row in exports[ME]] == [{"circle_name", "reason", "created_at"}] * 2
    assert exports[MEMBER] == []
    logged = " ".join(str(vars(record)) for record in caplog.records)
    assert str(ME) not in logged and str(MEMBER) not in logged


@pytest.mark.asyncio
async def test_what_cant_be_reported(circles_as, session_factory) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (ME, 1)])
    other = await make_circle(session_factory, [(MEMBER, 0)])
    mine, foreign = await member_ref(session_factory, circle_id, ME), await member_ref(session_factory, other, MEMBER)
    assert outcome(await report(circles_as, circle_id, ME, mine)) == (409, "not_yourself")
    assert outcome(await report(circles_as, circle_id, ME, foreign)) == (404, "member_not_found")
    assert outcome(await report(circles_as, circle_id, ME, reason="boring")) == (422, "validation_error")
    outside, unknown = await report(circles_as, other, ME), await report(circles_as, uuid.uuid4(), ME)
    assert outcome(outside) == (404, "not_found") and outside.content == unknown.content
    assert await rows_of(session_factory, CircleReport) == []


@pytest.mark.asyncio
async def test_reporting_has_its_own_limit(circles_as, session_factory) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (ME, 1)])
    answers = [await report(circles_as, circle_id, ME) for _ in range(11)]
    assert [a.status_code for a in answers] == [204] * 10 + [429]
    assert outcome(await circles_as(ME, "POST", "/invites/preview", {"code": "x"})) == (404, "invite_not_found")


@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["report", "deletion"])
async def test_reporting_someone_whose_account_is_being_deleted(circles_as, session_factory, first) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (ME, 1)])
    ref = await member_ref(session_factory, circle_id, ME)
    calls = {"report": report(circles_as, circle_id, OWNER, ref), "deletion": delete_person(session_factory, ME)}
    async with circle_locked(session_factory, circle_id, calls.pop(first)) as (_, (ahead,)):
        behind = asyncio.ensure_future(next(iter(calls.values())))
        await until_waiting(session_factory, 2)
    reported = await (ahead if first == "report" else behind)
    await asyncio.gather(ahead, behind)
    assert reported.status_code == (204 if first == "report" else 404)
    kept = [(r.reporter_user_id, r.reported_user_id) for r in await rows_of(session_factory, CircleReport)]
    assert kept == ([(OWNER, None)] if first == "report" else [])


@pytest.mark.asyncio
async def test_reports_outlive_both_people_and_the_circle(circles_as, session_factory) -> None:
    """They share no circle any more, so no circle's lock keeps the two deletions apart."""
    for _ in range(6):
        a, b = uuid.uuid4(), uuid.uuid4()
        circle_id = await make_circle(session_factory, [(a, 0), (b, 1)])
        refs = {p: await member_ref(session_factory, circle_id, p) for p in (a, b)}
        for reporter, reported in ((a, b), (b, a)):
            assert (await report(circles_as, circle_id, reporter, refs[reported])).status_code == 204
        await take_everyone_out(session_factory)
        await asyncio.wait_for(asyncio.gather(*(delete_person(session_factory, p) for p in (a, b))), timeout=20)
    rows = await rows_of(session_factory, CircleReport)
    assert len(rows) == 12 and not any(r.reporter_user_id or r.reported_user_id or r.handled_at for r in rows)


def _open_report(n: int, reporter: uuid.UUID, reported: uuid.UUID | None = None) -> CircleReport:
    return CircleReport(id=uuid.UUID(int=n), circle_id=uuid.uuid4(), circle_name="x", target_ref=uuid.uuid4(),
                        reporter_user_id=reporter, reported_user_id=reported, reason="spam")


@pytest.mark.asyncio
async def test_a_deletion_locks_reports_in_id_order(session_factory) -> None:
    rows = [_open_report(3, ME, OWNER), _open_report(2, OWNER, ME), _open_report(1, ME, MEMBER)]
    await assert_locked_in_id_order(session_factory, CircleReport, rows, ME)


@pytest.mark.asyncio
async def test_twenty_open_reports_are_the_most(circles_as, session_factory) -> None:
    circles = [await make_circle(session_factory, [(OWNER, 0), (ME, 1)]) for _ in range(2)]  # two: not one lock
    async with session_factory() as session:
        session.add_all([*(_open_report(n, ME) for n in range(1, 20)), _open_report(20, OWNER)])
        await session.commit()
    async with circle_locked(session_factory, circles[0], report(circles_as, circles[0], ME)) as (_, (ahead,)):
        behind = asyncio.ensure_future(report(circles_as, circles[1], ME))
        await until_waiting(session_factory, 2)  # its own circle is free: it's stuck on the person's lock
    answers = [await ahead, await behind]
    assert [a.status_code for a in answers] == [204, 409]
    for circle_id, first in zip(circles, answers):  # the one already open is still a no-op, the other refused
        again = await report(circles_as, circle_id, ME)
        assert (again.status_code, again.content) == (first.status_code, first.content)
    refused = next(a for a in answers if a.status_code == 409)
    assert outcome(refused) == (409, "too_many_open_reports")
    assert len([r for r in await rows_of(session_factory, CircleReport) if r.reporter_user_id == ME]) == 20
