"""What operators do with reports, and the metric that tells them (ADR 0013)."""

from __future__ import annotations

import asyncio
import gc
import logging
import math
import uuid

import pytest
from prometheus_client import REGISTRY

from app.circles import metrics
from app.circles.models import Circle, CircleReport
from tests.conftest import ADMIN
from tests.test_circles_invites import ME, MEMBER, OWNER, outcome
from tests.test_circles_membership import make_circle, member_ref, rows_of
from tests.test_circles_reports import report

pytestmark = pytest.mark.usefixtures("circles_on")


async def open_reports() -> float:
    """As Prometheus reads it: from a thread that isn't the app's."""
    return await asyncio.to_thread(REGISTRY.get_sample_value, "ecorise_circle_reports_open")


@pytest.mark.asyncio
async def test_list_handle_and_close(circles_as, session_factory, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1), (ME, 2)])
    ref = await member_ref(session_factory, circle_id, MEMBER)
    for args in ((ME, ref), (ME, None), (OWNER, ref)):
        assert (await report(circles_as, circle_id, *args)).status_code == 204
    assert await open_reports() == 3

    listed = await circles_as(ADMIN, "GET", "/admin/circles/reports")
    assert listed.headers["Cache-Control"] == "no-store"
    page = listed.json()
    assert page["total"] == 3 and [
        (r["target_ref"], r["reporter_user_id"], r["reported_user_id"]) for r in page["items"]
    ] == [(ref, str(ME), str(MEMBER)), (str(circle_id), str(ME), None), (ref, str(OWNER), str(MEMBER))]

    handle = f"/admin/circles/reports/{page['items'][0]['id']}/handled"
    assert (await circles_as(ADMIN, "POST", handle)).status_code == 204
    last = (await circles_as(ADMIN, "GET", "/admin/circles/reports")).json()["items"][-1]
    assert last["handled_at"] and (last["reporter_user_id"], last["reported_user_id"]) == (None, None)
    assert (await circles_as(ADMIN, "POST", handle)).status_code == 204
    assert (await circles_as(ADMIN, "GET", "/admin/circles/reports")).json()["items"][-1] == last
    assert await open_reports() == 2
    assert (await report(circles_as, circle_id, ME, ref)).status_code == 204  # it happened again: a new one
    assert await open_reports() == 3

    assert (await circles_as(ADMIN, "DELETE", f"/admin/circles/{circle_id}")).status_code == 204
    assert await rows_of(session_factory, Circle) == []
    assert len(await rows_of(session_factory, CircleReport)) == 4 and await open_reports() == 3
    logged = " ".join(str(vars(record)) for record in caplog.records)
    assert not any(str(person) in logged for person in (ME, MEMBER, OWNER))


@pytest.mark.asyncio
async def test_only_super_admins_and_only_what_exists(circles_as, session_factory) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0)])
    for method, path in (("GET", "/admin/circles/reports"), ("DELETE", f"/admin/circles/{circle_id}"),
                         ("POST", f"/admin/circles/reports/{uuid.uuid4()}/handled")):
        assert outcome(await circles_as(OWNER, method, path)) == (403, "forbidden")
    missing = await circles_as(ADMIN, "POST", f"/admin/circles/reports/{uuid.uuid4()}/handled")
    assert outcome(missing) == (404, "report_not_found")
    assert outcome(await circles_as(ADMIN, "DELETE", f"/admin/circles/{uuid.uuid4()}")) == (404, "not_found")
    assert len(await rows_of(session_factory, Circle)) == 1


@pytest.mark.asyncio
async def test_a_count_that_fails_or_hangs_is_unknown_not_zero(circles_as, monkeypatch) -> None:
    async def broken(_session) -> int:
        raise ConnectionError("database down")

    async def slow(_session) -> int:
        return await asyncio.sleep(30, 1)

    monkeypatch.setattr(metrics, "TIMEOUT_SECONDS", 0.2)
    for count in (broken, slow):
        monkeypatch.setattr(metrics, "count_open", count)
        assert math.isnan(await open_reports())


@pytest.mark.asyncio
async def test_a_scrape_after_the_loop_ended_is_unknown(circles_as, recwarn) -> None:
    ended = asyncio.new_event_loop()
    ended.close()
    metrics.serve_open_reports(ended)
    assert math.isnan(await open_reports())
    gc.collect()
    assert not [w for w in recwarn if "never awaited" in str(w.message)]
