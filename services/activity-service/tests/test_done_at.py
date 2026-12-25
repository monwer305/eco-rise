"""`done_seconds_ago` on POST /activities/log: when the activity was actually done (`done_at`)."""

from __future__ import annotations

import datetime as dt
import uuid

import pytest
from sqlalchemy import select

from app.models.award_outbox import AwardOutbox
from app.models.user_activity import UserActivity
from app.schemas.submission import MAX_DONE_SECONDS_AGO
from tests.conftest import make_admin_user
from tests.test_award_outbox import _deliver_due, rabbit  # noqa: F401  pylint: disable=unused-import
from tests.test_impact import _as
from tests.test_limits import _activity, _count, _log, clear_overrides, sent  # noqa: F401  pylint: disable=unused-import


def _times(body: dict) -> tuple[dt.datetime, dt.datetime | None]:
    done_at = body["done_at"]
    return dt.datetime.fromisoformat(body["created_at"]), dt.datetime.fromisoformat(done_at) if done_at else None


@pytest.mark.asyncio
@pytest.mark.parametrize("seconds", [0, 5400, MAX_DONE_SECONDS_AGO])
async def test_done_at_is_the_acceptance_time_minus_the_seconds(client, session_factory, seconds):
    activity = await _activity(client, session_factory)
    response = await _log(client, activity["id"], done_seconds_ago=seconds)
    assert response.status_code == 201, response.text
    created_at, done_at = _times(response.json())
    assert done_at == created_at - dt.timedelta(seconds=seconds)  # exact, to the microsecond
    async with session_factory() as session:
        saved = (await session.scalars(select(UserActivity))).one()
    assert (saved.created_at, saved.done_at) == (created_at, done_at)

    [mine] = (await client.get("/activities/my")).json()["items"]
    [exported] = (await client.get("/activities/my/export")).json()["submissions"]
    assert mine["done_at"] == exported["done_at"] == response.json()["done_at"]


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [{}, {"done_seconds_ago": None}])
async def test_absent_is_unknown_never_now(client, session_factory, body):
    activity = await _activity(client, session_factory)
    response = await _log(client, activity["id"], **body)
    assert response.status_code == 201, response.text
    assert response.json()["done_at"] is None
    async with session_factory() as session:
        assert (await session.scalars(select(UserActivity.done_at))).all() == [None]


@pytest.mark.asyncio
@pytest.mark.parametrize("value", [-1, MAX_DONE_SECONDS_AGO + 1, 10**30, "60", 60.0, 1.5, True, False, [60]])
async def test_anything_but_an_integer_in_range_is_refused(client, session_factory, value):
    activity = await _activity(client, session_factory)
    response = await _log(client, activity["id"], done_seconds_ago=value)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert await _count(session_factory) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("retry", [{"done_seconds_ago": 9000}, {}])
async def test_a_retry_keeps_the_first_done_at(client, session_factory, retry):
    activity = await _activity(client, session_factory)
    key = str(uuid.uuid4())
    first = await _log(client, activity["id"], key, done_seconds_ago=60)
    again = await _log(client, activity["id"], key, **retry)  # later, so more seconds ago
    assert again.status_code == 201 and again.headers["Idempotent-Replayed"] == "true"
    assert again.json() == first.json() and first.json()["done_at"]

    # A first attempt that didn't say stays unknown, whatever the retry says.
    unknown = await _log(client, activity["id"], "unknown")
    assert (await _log(client, activity["id"], "unknown", done_seconds_ago=5)).json() == unknown.json()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("limit", "code"),
    [({"daily_limit": 1}, "daily_limit_reached"), ({"cooldown_seconds": 3600}, "cooldown_active")],
)
async def test_backdating_does_not_get_around_a_limit(client, session_factory, limit, code):
    activity = await _activity(client, session_factory, **limit)
    # The first is "from two days ago", yet it uses up today's allowance...
    first = await _log(client, activity["id"], done_seconds_ago=2 * 86400)
    assert first.status_code == 201
    assert first.json()["earned_points"] == 2
    today = {"day": _times(first.json())[0].date().isoformat(), "logs": 1, "impact": {}}
    assert first.json()["today"] == today
    # ...and another day's date doesn't open a new one.
    for seconds in (0, 3 * 86400, MAX_DONE_SECONDS_AGO):
        refused = await _log(client, activity["id"], done_seconds_ago=seconds)
        assert refused.status_code == 429 and refused.json()["error"]["code"] == code
    assert await _count(session_factory) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [{"done_seconds_ago": 5400}, {"done_seconds_ago": 0}, {}])
async def test_the_event_carries_done_at_unchanged_through_retries(client, session_factory, rabbit, body):  # noqa: F811
    activity = await _activity(client, session_factory)
    logged = (await _log(client, activity["id"], **body)).json()  # the broker is down
    assert await _deliver_due(session_factory) == 0  # and again
    assert await _count(session_factory, AwardOutbox) == 1

    rabbit.down = False
    assert await _deliver_due(session_factory) == 1
    [event] = rabbit.bodies
    created_at, done_at = _times(logged)
    sent_done_at = event["data"]["done_at"]
    assert (dt.datetime.fromisoformat(sent_done_at) if sent_done_at else None) == done_at
    assert dt.datetime.fromisoformat(event["occurred_at"]) == created_at
    if body.get("done_seconds_ago") == 0:
        assert sent_done_at == event["occurred_at"]
    assert "done_at" not in event  # the legacy flat fields get nothing new


@pytest.mark.asyncio
async def test_the_frozen_http_fallback_gets_nothing_new(client, session_factory, sent):  # noqa: F811
    activity = await _activity(client, session_factory)
    logged = (await _log(client, activity["id"], done_seconds_ago=60)).json()
    [award] = sent
    assert set(award) == {"event_id", "user_id", "activity_id", "points", "impact", "occurred_at"}
    assert dt.datetime.fromisoformat(award["occurred_at"]) == _times(logged)[0]


@pytest.mark.asyncio
async def test_admin_review_shows_done_at(client, session_factory):
    activity = await _activity(client, session_factory)
    logged = (await _log(client, activity["id"], done_seconds_ago=60)).json()
    _as(client, make_admin_user(), session_factory)
    [item] = (await client.get("/activities/submissions")).json()["items"]
    assert item["done_at"] == logged["done_at"]
