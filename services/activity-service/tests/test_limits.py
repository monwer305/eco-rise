"""Light limits (daily cap, cooldown) and Idempotency-Key on POST /activities/log."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from httpx import AsyncClient
from sqlalchemy import func, select, update

from app.models.award_outbox import AwardOutbox
from app.models.user_activity import UserActivity
from app.services import leaderboard_client
from app.services.limits import check_limits, parse_idempotency_key
from tests.conftest import make_admin_user, make_regular_user
from tests.test_activity_endpoints import _get_app
from tests.test_impact import _as


@pytest.fixture(autouse=True)
def sent(monkeypatch) -> list[dict]:
    """Awards delivered to the (stub) leaderboard; delivered outbox rows are deleted."""
    delivered: list[dict] = []

    class Leaderboard:
        async def award_points(self, **kwargs) -> None:
            delivered.append(kwargs)

    monkeypatch.setattr(leaderboard_client, "get_leaderboard_client", lambda: Leaderboard())
    return delivered


@pytest.fixture(autouse=True)
def clear_overrides(client):
    yield
    _get_app(client).dependency_overrides.clear()


async def _activity(client: AsyncClient, session_factory, **fields) -> dict:
    _as(client, make_admin_user(), session_factory)
    body = {"title": f"Act {uuid.uuid4().hex[:8]}", "category": "OTHER", "points": 2, **fields}
    created = await client.post("/activities/", json=body)
    assert created.status_code == 201, created.text
    _as(client, make_regular_user(), session_factory)
    return created.json()


async def _log(client: AsyncClient, activity_id: str, key: str | None = None, **body):
    headers = {"Idempotency-Key": key} if key else {}
    return await client.post("/activities/log", json={"activity_id": activity_id, **body}, headers=headers)


async def _count(session_factory, model=UserActivity) -> int:
    async with session_factory() as session:
        return (await session.execute(select(func.count()).select_from(model))).scalar_one()


async def _backdate(session_factory, seconds: int) -> None:
    async with session_factory() as session:
        await session.execute(
            update(UserActivity).values(created_at=UserActivity.created_at - timedelta(seconds=seconds))
        )
        await session.commit()


# --- limits ---------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_activity_without_limits_can_be_logged_freely(client, session_factory):
    activity = await _activity(client, session_factory)
    assert activity["daily_limit"] is None and activity["cooldown_seconds"] is None
    for _ in range(5):
        assert (await _log(client, activity["id"])).status_code == 201


@pytest.mark.asyncio
async def test_daily_limit_refuses_kindly_and_says_when_it_resets(client, session_factory, sent):
    activity = await _activity(client, session_factory, daily_limit=2)
    assert (await _log(client, activity["id"])).status_code == 201
    assert (await _log(client, activity["id"])).status_code == 201

    refused = await _log(client, activity["id"])
    assert refused.status_code == 429
    error = refused.json()["error"]
    assert error["code"] == "daily_limit_reached"
    assert "2 times today" in error["message"] and "Thank you" in error["message"]
    wait = int(refused.headers["Retry-After"])
    assert 1 <= wait <= 86400
    assert await _count(session_factory) == 2  # nothing saved, nothing sent
    assert len(sent) == 2 and await _count(session_factory, AwardOutbox) == 0


@pytest.mark.asyncio
async def test_daily_limit_counts_only_today_and_only_this_activity(client, session_factory):
    capped = await _activity(client, session_factory, daily_limit=1)
    other = await _activity(client, session_factory, daily_limit=1)
    assert (await _log(client, capped["id"])).status_code == 201
    assert (await _log(client, other["id"])).status_code == 201  # a different activity
    assert (await _log(client, capped["id"])).status_code == 429

    await _backdate(session_factory, 86400)  # yesterday's logs don't count today
    assert (await _log(client, capped["id"])).status_code == 201


@pytest.mark.asyncio
async def test_limits_are_per_person(client, session_factory):
    activity = await _activity(client, session_factory, daily_limit=1)
    assert (await _log(client, activity["id"])).status_code == 201
    _as(client, make_admin_user(), session_factory)  # someone else
    assert (await _log(client, activity["id"])).status_code == 201


@pytest.mark.asyncio
async def test_cooldown_refuses_until_it_has_passed(client, session_factory):
    activity = await _activity(client, session_factory, cooldown_seconds=3600)
    assert (await _log(client, activity["id"])).status_code == 201

    refused = await _log(client, activity["id"])
    assert refused.status_code == 429
    assert refused.json()["error"]["code"] == "cooldown_active"
    assert "1 hour" in refused.json()["error"]["message"]
    assert 3500 <= int(refused.headers["Retry-After"]) <= 3600

    await _backdate(session_factory, 3601)
    assert (await _log(client, activity["id"])).status_code == 201


@pytest.mark.asyncio
async def test_limit_check_at_the_edges(client, session_factory):
    activity = await _activity(client, session_factory, daily_limit=1)

    class Activity:  # just what check_limits reads
        id = uuid.UUID(activity["id"])
        daily_limit = 1
        cooldown_seconds = 0

    user = uuid.uuid4()
    async with session_factory() as session:
        just_before_midnight = datetime(2026, 1, 1, 23, 59, 59, tzinfo=UTC)
        session.add(UserActivity(user_id=user, activity_id=Activity.id, created_at=just_before_midnight))
        await session.flush()
        with pytest.raises(HTTPException) as exc:
            await check_limits(session, Activity, user, now=just_before_midnight + timedelta(milliseconds=500))
        assert exc.value.headers == {"Retry-After": "1"}
        # A new UTC day: allowed again
        await check_limits(session, Activity, user, now=datetime(2026, 1, 2, 0, 0, 0, tzinfo=UTC))
        await session.rollback()


@pytest.mark.asyncio
async def test_admin_can_set_change_and_remove_limits(client, session_factory):
    activity = await _activity(client, session_factory, daily_limit=3, cooldown_seconds=60)
    assert (activity["daily_limit"], activity["cooldown_seconds"]) == (3, 60)
    _as(client, make_admin_user(), session_factory)
    changed = await client.put(f"/activities/{activity['id']}", json={"daily_limit": None, "cooldown_seconds": 10})
    assert changed.status_code == 200, changed.text
    assert (changed.json()["daily_limit"], changed.json()["cooldown_seconds"]) == (None, 10)


@pytest.mark.asyncio
@pytest.mark.parametrize("fields", [{"daily_limit": 0}, {"cooldown_seconds": -1}, {"cooldown_seconds": 604801}])
async def test_invalid_limits_are_rejected(client, session_factory, fields):
    _as(client, make_admin_user(), session_factory)
    response = await client.post("/activities/", json={"title": "Bad", "category": "OTHER", "points": 1, **fields})
    assert response.status_code == 422


# --- idempotency ----------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_retry_with_the_same_key_counts_once(client, session_factory, sent):
    activity = await _activity(client, session_factory)
    key = str(uuid.uuid4())
    first = await _log(client, activity["id"], key, notes="walked")
    again = await _log(client, activity["id"], key, notes="walked")
    assert first.status_code == again.status_code == 201
    assert again.json() == first.json()
    assert again.headers["Idempotent-Replayed"] == "true"
    assert "Idempotent-Replayed" not in first.headers
    assert await _count(session_factory) == 1
    assert [a["event_id"] for a in sent] == [first.json()["id"]]  # sent once
    assert await _count(session_factory, AwardOutbox) == 0


@pytest.mark.asyncio
async def test_retry_is_returned_even_when_a_limit_was_reached(client, session_factory):
    activity = await _activity(client, session_factory, daily_limit=1)
    key = str(uuid.uuid4())
    first = await _log(client, activity["id"], key)
    assert (await _log(client, activity["id"], key)).json() == first.json()  # not a 429


@pytest.mark.asyncio
async def test_same_key_for_a_different_log_is_a_conflict(client, session_factory):
    activity = await _activity(client, session_factory)
    other = await _activity(client, session_factory)
    key = "k-1"
    assert (await _log(client, activity["id"], key)).status_code == 201
    for body in ({"activity_id": other["id"]}, {"activity_id": activity["id"], "notes": "different"}):
        reused = await client.post("/activities/log", json=body, headers={"Idempotency-Key": key})
        assert reused.status_code == 409
        assert reused.json()["error"]["code"] == "idempotency_key_reused"
    assert await _count(session_factory) == 1


@pytest.mark.asyncio
async def test_keys_belong_to_one_person(client, session_factory):
    activity = await _activity(client, session_factory)
    assert (await _log(client, activity["id"], "shared-key")).status_code == 201
    _as(client, make_admin_user(), session_factory)
    other = await _log(client, activity["id"], "shared-key")
    assert other.status_code == 201 and "Idempotent-Replayed" not in other.headers
    assert await _count(session_factory) == 2


@pytest.mark.asyncio
async def test_parallel_retries_with_one_key_save_one_log(client, session_factory):
    activity = await _activity(client, session_factory)
    responses = await asyncio.gather(*[_log(client, activity["id"], "same") for _ in range(5)])
    assert {r.status_code for r in responses} == {201}
    assert len({r.json()["id"] for r in responses}) == 1
    assert await _count(session_factory) == 1


@pytest.mark.asyncio
async def test_parallel_logs_cannot_pass_the_daily_limit_together(client, session_factory):
    activity = await _activity(client, session_factory, daily_limit=2)
    responses = await asyncio.gather(*[_log(client, activity["id"]) for _ in range(6)])
    assert sorted(r.status_code for r in responses) == [201, 201, 429, 429, 429, 429]
    assert await _count(session_factory) == 2


@pytest.mark.parametrize("value", ["", "has space", "x" * 256, "tab\t", "ünïcode"])
def test_unusable_keys_are_rejected(value):
    with pytest.raises(HTTPException) as exc:
        parse_idempotency_key(value)
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_unusable_key_is_a_400_before_anything_is_saved(client, session_factory):
    activity = await _activity(client, session_factory)
    response = await _log(client, activity["id"], "has space")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_idempotency_key"
    assert await _count(session_factory) == 0
