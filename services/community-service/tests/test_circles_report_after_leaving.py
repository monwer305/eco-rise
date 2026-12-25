"""Reporting a circle while leaving it, or after being removed from it (ADR 0013)."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging

import pytest
from sqlalchemy import delete, update

from app.circles import reports, service
from app.circles.membership import lock_circle
from app.circles.models import Circle, CircleRemoval, CircleReport, ReportReason
from app.circles.moderation import remove_member
from app.models import utcnow
from app.services.user_data import delete_user_data, lock_user
from tests.test_circles_invites import ME, MEMBER, OWNER, outcome
from tests.test_circles_join import until_waiting
from tests.test_circles_membership import delete_person, make_circle, member_ref, members, rows_of
from tests.test_circles_report_handling import open_reports
from tests.test_circles_reports import _open_report, report

pytestmark = pytest.mark.usefixtures("circles_on")


async def leave(call, person, circle_id, successor=None, **about):
    return await call(person, "POST", f"/{circle_id}/leave", {"successor_id": successor, "report": about or None})


async def kept(session_factory) -> list[tuple]:
    return [(r.reporter_user_id, r.reported_user_id, str(r.target_ref), r.circle_name)
            for r in await rows_of(session_factory, CircleReport)]


@pytest.fixture
def removed(circles_as, session_factory):
    """``await removed()``: a circle ME was just removed from, and the references of both others."""
    async def make() -> tuple:
        circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1), (ME, 2)])
        ref, mine = [await member_ref(session_factory, circle_id, p) for p in (MEMBER, ME)]
        assert (await circles_as(OWNER, "DELETE", f"/{circle_id}/members/{mine}")).status_code == 204
        return circle_id, ref, mine

    return make


@pytest.mark.asyncio
async def test_leaving_with_a_report(circles_as, session_factory, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1), (ME, 2)])
    refs = {p: await member_ref(session_factory, circle_id, p) for p in (OWNER, MEMBER)}
    before = (await circles_as(OWNER, "GET", f"/{circle_id}/removals")).json()
    answer = await leave(circles_as, ME, circle_id, reason="hate", member_id=refs[OWNER])
    assert (answer.status_code, answer.content) == (204, b"")
    assert (await circles_as(OWNER, "GET", f"/{circle_id}/removals")).json() == before
    assert (await leave(circles_as, OWNER, circle_id, refs[MEMBER], reason="spam")).status_code == 204  # hands over
    assert (await leave(circles_as, MEMBER, circle_id, reason="other")).status_code == 204  # the last one: closes it
    assert await rows_of(session_factory, Circle) == []
    assert set(await kept(session_factory)) == {
        (ME, OWNER, refs[OWNER], "Family"), (OWNER, None, str(circle_id), "Family"), (MEMBER, None, str(circle_id), "Family")}
    assert await open_reports() == 3
    logged = " ".join(str(vars(record)) for record in caplog.records)
    assert not any(str(person) in logged for person in (ME, MEMBER, OWNER))


@pytest.mark.asyncio
async def test_a_refused_report_or_leave_changes_nothing(circles_as, session_factory) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1), (ME, 2)])
    other = await make_circle(session_factory, [(MEMBER, 0)])
    mine, foreign = await member_ref(session_factory, circle_id, ME), await member_ref(session_factory, other, MEMBER)
    async with session_factory() as session:
        session.add_all(_open_report(n, ME) for n in range(1, 21))
        await session.commit()
    everyone = await members(session_factory, circle_id)
    for person, about, refusal in (
        (ME, {"reason": "spam", "member_id": mine}, (409, "not_yourself")),
        (ME, {"reason": "spam", "member_id": foreign}, (404, "member_not_found")),
        (ME, {"reason": "boring"}, (422, "validation_error")),
        (ME, {"reason": "spam"}, (409, "too_many_open_reports")),
        (OWNER, {"reason": "spam"}, (409, "successor_required")),  # and so no report either
    ):
        assert outcome(await leave(circles_as, person, circle_id, **about)) == refusal
    assert outcome(await leave(circles_as, ME, other, reason="spam")) == (404, "not_found")
    # Four of the ten tries a minute are gone; leaving without a report uses none.
    answers = [await report(circles_as, circle_id, ME) for _ in range(6)]
    assert [a.status_code for a in answers] == [409] * 6
    assert (await leave(circles_as, ME, circle_id, reason="spam")).status_code == 429
    assert await members(session_factory, circle_id) == everyone and len(await kept(session_factory)) == 20
    assert (await leave(circles_as, ME, circle_id)).status_code == 204
    assert outcome(await report(circles_as, circle_id, MEMBER, mine)) == (404, "member_not_found")


@pytest.mark.asyncio
async def test_someone_removed_can_report_the_circle_only(circles_as, session_factory, removed) -> None:
    circle_id, ref, mine = await removed()
    assert (await circles_as(OWNER, "PATCH", f"/{circle_id}", {"name": "Renamed"})).status_code == 200
    before = [(await circles_as(OWNER, "GET", f"/{circle_id}{path}")).json() for path in ("", "/members", "/removals")]
    inside = await report(circles_as, circle_id, ME, ref)
    assert outcome(inside) == (404, "member_not_found")
    assert (await leave(circles_as, MEMBER, circle_id)).status_code == 204
    for target in (ref, mine, str(circle_id)):  # gone, themselves, nonsense: the same answer
        assert (await report(circles_as, circle_id, ME, target)).content == inside.content
    assert [(await report(circles_as, circle_id, ME)).status_code for _ in range(2)] == [204, 204]
    assert await kept(session_factory) == [(ME, None, str(circle_id), "Family")]  # the name they knew
    after = [(await circles_as(OWNER, "GET", f"/{circle_id}{path}")).json() for path in ("", "/members", "/removals")]
    assert after[2] == before[2] and after[0]["member_count"] == before[0]["member_count"] - 1

    assert outcome(await report(circles_as, circle_id, MEMBER)) == (404, "not_found")  # simply left
    (removal,) = after[2]["items"]
    assert (await circles_as(OWNER, "DELETE", f"/{circle_id}/removals/{removal['id']}")).status_code == 204
    # Lifting it, seconds later or after the report was handled, doesn't take that away.
    async with session_factory() as session:
        await session.execute(delete(CircleReport))
        await session.commit()
    assert (await report(circles_as, circle_id, ME, ref)).content == inside.content
    assert (await report(circles_as, circle_id, ME)).status_code == 204
    assert await kept(session_factory) == [(ME, None, str(circle_id), "Family")]


@pytest.mark.asyncio
@pytest.mark.parametrize("lifted", [False, True])
@pytest.mark.parametrize(("ago", "status"), [(dt.timedelta(days=30, seconds=-30), 204), (dt.timedelta(days=30), 404)])
async def test_for_thirty_days(circles_as, session_factory, removed, ago, status, lifted) -> None:
    circle_id, *_ = await removed()
    async with session_factory() as session:
        # From the removal, not from when it was lifted.
        changes = {"lifted_at": utcnow(), "name_then": None} if lifted else {}
        await session.execute(update(CircleRemoval).values(removed_at=utcnow() - ago, **changes))
        await session.commit()
    assert (await reportable(circles_as, ME))["total"] == (1 if status == 204 else 0)  # the same rule
    assert (await report(circles_as, circle_id, ME)).status_code == status


async def reportable(call, person, query: str = "") -> dict:
    answer = await call(person, "GET", f"/reportable{query}")
    assert answer.status_code == 200 and answer.headers["Cache-Control"] == "no-store"
    return answer.json()


@pytest.mark.asyncio
async def test_the_list_of_circles_to_report(circles_as, session_factory, removed) -> None:
    first, *_ = await removed()
    second, *_ = await removed()
    await circles_as(OWNER, "PATCH", f"/{second}", {"name": "Renamed"})
    async with session_factory() as session:
        await session.execute(
            update(CircleRemoval).where(CircleRemoval.circle_id == first).values(circle_name="Old", removed_at=utcnow() - dt.timedelta(days=3))
        )
        await session.commit()
    until = {r.circle_id: r.removed_at + dt.timedelta(days=30) for r in await rows_of(session_factory, CircleRemoval)}
    seen = await reportable(circles_as, ME)
    assert (seen["total"], seen["limit"], seen["offset"]) == (2, 50, 0)
    assert [(i["circle_id"], i["name"]) for i in seen["items"]] == [(str(second), "Family"), (str(first), "Old")]
    assert all(set(i) == {"circle_id", "name", "report_until"} for i in seen["items"])
    assert [dt.datetime.fromisoformat(i["report_until"]) for i in seen["items"]] == [until[second], until[first]]
    page = await reportable(circles_as, ME, "?limit=1&offset=1")
    assert (page["items"], page["total"]) == (seen["items"][1:], 2)
    assert (await circles_as(ME, "GET", "/reportable?limit=0")).status_code == 422

    # Only for the person it happened to: not the owner, a member, or someone who left.
    assert (await leave(circles_as, MEMBER, first)).status_code == 204
    assert [(await reportable(circles_as, p))["total"] for p in (OWNER, MEMBER)] == [0, 0]

    # Lifting changes nothing in it; joining again takes the circle off; so does closing it.
    (removal,) = (await circles_as(OWNER, "GET", f"/{second}/removals")).json()["items"]
    assert (await circles_as(OWNER, "DELETE", f"/{second}/removals/{removal['id']}")).status_code == 204
    assert await reportable(circles_as, ME) == seen
    code = (await circles_as(OWNER, "PUT", f"/{second}/invite")).json()["code"]
    assert (await circles_as(ME, "POST", "/join", {"code": code, "consent_version": 1})).status_code == 201
    assert (await reportable(circles_as, ME))["items"] == seen["items"][1:]
    assert (await circles_as(OWNER, "DELETE", f"/{first}")).status_code == 204
    assert await reportable(circles_as, ME) == {"items": [], "total": 0, "limit": 50, "offset": 0}


@pytest.mark.asyncio
async def test_the_list_ends_with_the_account(circles_as, session_factory, removed) -> None:
    await removed()
    await delete_person(session_factory, ME)
    assert (await reportable(circles_as, ME))["total"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["report", "deletion"])
async def test_reporting_while_the_own_account_is_deleted(circles_as, session_factory, removed, first) -> None:
    circle_id, *_ = await removed()
    async with session_factory() as ahead:
        if first == "report":
            await lock_user(ahead, ME)
            assert await reports.report_as_removed(ahead, circle_id, ME, ReportReason.SPAM, None)
            behind = asyncio.ensure_future(delete_person(session_factory, ME))
        else:
            await delete_user_data(ahead, ME)
            behind = asyncio.ensure_future(report(circles_as, circle_id, ME))
        await until_waiting(session_factory, 1)
        await ahead.commit()
    result = await asyncio.wait_for(behind, 10)
    assert first == "report" or outcome(result) == (401, "unauthorized")
    expected = [(None, None, str(circle_id), "Family")] if first == "report" else []
    assert await kept(session_factory) == expected


@pytest.mark.asyncio
async def test_reporting_while_the_circle_closes(circles_as, session_factory, removed) -> None:
    circle_id, *_ = await removed()
    async with session_factory() as closing:
        await lock_circle(closing, circle_id)
        await service.close_circle(closing, circle_id)
        reporting = asyncio.ensure_future(report(circles_as, circle_id, ME))
        done, _ = await asyncio.wait([reporting], timeout=5)
        await closing.commit()
    assert reporting in done and (await reporting).status_code == 204  # didn't wait for the circle's lock
    assert await kept(session_factory) == [(ME, None, str(circle_id), "Family")]
    assert outcome(await report(circles_as, circle_id, ME)) == (404, "not_found")  # the removal went with it


@pytest.mark.asyncio
async def test_removed_while_the_report_waited(circles_as, session_factory) -> None:
    """They were a member when they sent it, and are someone removed when it's their turn."""
    circle_id = await make_circle(session_factory, [(OWNER, 0), (ME, 1)])
    async with session_factory() as removing:
        await lock_circle(removing, circle_id)
        await remove_member(removing, circle_id, ME, None)
        behind = asyncio.ensure_future(report(circles_as, circle_id, ME))
        await until_waiting(session_factory, 1)
        await removing.commit()
    assert (await asyncio.wait_for(behind, 10)).status_code == 204
    assert await kept(session_factory) == [(ME, None, str(circle_id), "Family")]
