"""CIRCLES_ENABLED off, as by default: people's routes go, the operators' tools stay (ADR 0013)."""

from __future__ import annotations

import uuid

import pytest

from app.circles.models import Circle, CircleReport
from tests.conftest import ADMIN
from tests.test_circles_invites import ME, OWNER, outcome
from tests.test_circles_membership import make_circle, rows_of
from tests.test_circles_report_handling import open_reports


@pytest.mark.asyncio
async def test_reports_are_still_counted_and_handled(circles_as, session_factory) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (ME, 1)])
    async with session_factory() as session:
        session.add_all(CircleReport(circle_id=circle_id, circle_name="Family", target_ref=uuid.uuid4(), reason="spam",
                                     reporter_user_id=ME, reported_user_id=OWNER) for _ in range(2))
        await session.commit()
    assert await open_reports() == 2

    for method, path in (("GET", ""), ("GET", "/reportable"), ("GET", f"/{circle_id}"), ("POST", f"/{circle_id}/reports"),
                         ("DELETE", f"/{circle_id}/members/{uuid.uuid4()}"), ("POST", f"/{circle_id}/challenges"), ("GET", "/blocks")):
        assert outcome(await circles_as(ME, method, path)) == (404, "not_found"), (method, path)

    listing, closing = ("GET", "/admin/circles/reports"), ("DELETE", f"/admin/circles/{circle_id}")
    listed = await circles_as(ADMIN, *listing)
    assert (listed.status_code, listed.json()["total"]) == (200, 2)
    handling = ("POST", f"/admin/circles/reports/{listed.json()['items'][0]['id']}/handled")
    for call in (listing, handling, closing):
        assert outcome(await circles_as(ME, *call)) == (403, "forbidden")
    assert await open_reports() == 2
    for call in (handling, closing):
        assert (await circles_as(ADMIN, *call)).status_code == 204
    assert await open_reports() == 1 and await rows_of(session_factory, Circle) == []
