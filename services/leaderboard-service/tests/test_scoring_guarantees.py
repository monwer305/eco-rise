"""Idempotency, concurrency safety and monthly periods of score updates (real Postgres)."""

import asyncio
import datetime as dt
import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.security import get_token_payload, require_super_admin
from app.models import LeaderboardSnapshot, ScoreEvent, UserScore, month_start, utcnow
from app.services.leaderboard import record_score_event
from app.workers.rabbitmq import InvalidMessage, parse_message
from tests.test_leaderboard_endpoints import INTERNAL_SECRET, _post_score


def _previous_month_iso() -> str:
    first_of_this_month = month_start(utcnow())
    return dt.datetime.combine(
        first_of_this_month - dt.timedelta(days=3), dt.time(12, 0), tzinfo=dt.UTC
    ).isoformat()


async def _count(session_factory, model) -> int:
    async with session_factory() as session:
        return await session.scalar(select(func.count()).select_from(model))  # pylint: disable=not-callable


# --- idempotency --------------------------------------------------------------------------


def test_duplicate_event_is_applied_once(client: TestClient, session_factory) -> None:
    user_id, event_id = uuid.uuid4(), uuid.uuid4()
    first = _post_score(client, user_id, 30, event_id=event_id)
    again = _post_score(client, user_id, 30, event_id=event_id, expected_status=200)

    assert first["applied"] is True and first["new_total_points"] == 30
    assert again["applied"] is False and again["new_total_points"] == 30
    assert asyncio.run(_count(session_factory, ScoreEvent)) == 1


def test_missing_event_id_is_rejected(client: TestClient) -> None:
    response = client.post(
        "/internal/leaderboard/update",
        headers={"X-Internal-Secret": INTERNAL_SECRET},
        json={"user_id": str(uuid.uuid4()), "points": 5},
    )
    assert response.status_code == 422


@pytest.mark.parametrize("secret", ["", "wrong", INTERNAL_SECRET + "x"])
def test_wrong_internal_secret_is_rejected(client: TestClient, secret: str) -> None:
    response = client.post(
        "/internal/leaderboard/update",
        headers={"X-Internal-Secret": secret},
        json={"event_id": str(uuid.uuid4()), "user_id": str(uuid.uuid4()), "points": 5},
    )
    assert response.status_code == 401


# --- concurrency ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_concurrent_awards_are_not_lost(session_factory) -> None:
    """The old read-modify-write lost updates; the upsert must not."""

    user_id = uuid.uuid4()

    async def award(points: int, event_id: uuid.UUID):
        async with session_factory() as session:
            result = await record_score_event(session, event_id=event_id, user_id=user_id, points=points)
            await session.commit()
            return result

    await asyncio.gather(*(award(i, uuid.uuid4()) for i in range(1, 21)))
    duplicate = uuid.uuid4()
    results = await asyncio.gather(*(award(7, duplicate) for _ in range(5)))

    async with session_factory() as session:
        score = await session.get(UserScore, user_id)
    assert score.total_points == sum(range(1, 21)) + 7
    assert score.monthly_points == sum(range(1, 21)) + 7
    assert sum(r.applied for r in results) == 1


# --- monthly periods -----------------------------------------------------------------------


def test_monthly_points_restart_in_a_new_month(client: TestClient) -> None:
    user_id = uuid.uuid4()
    _post_score(client, user_id, 100, occurred_at=_previous_month_iso())
    result = _post_score(client, user_id, 15)

    assert result["new_total_points"] == 115
    assert result["new_monthly_points"] == 15


def test_late_event_from_previous_month_does_not_touch_current_month(client: TestClient) -> None:
    user_id = uuid.uuid4()
    _post_score(client, user_id, 15)
    result = _post_score(client, user_id, 100, occurred_at=_previous_month_iso())

    assert result["new_total_points"] == 115
    assert result["new_monthly_points"] == 15


def test_monthly_board_only_counts_current_month(client: TestClient, everyone_public) -> None:
    last_month_only, this_month = uuid.uuid4(), uuid.uuid4()
    _post_score(client, last_month_only, 500, occurred_at=_previous_month_iso())
    _post_score(client, this_month, 20)

    monthly = client.get("/leaderboard/monthly").json()
    assert [e["user_id"] for e in monthly["items"]] == [str(this_month)]
    assert monthly["total"] == 1

    global_board = client.get("/leaderboard/global").json()
    assert [e["user_id"] for e in global_board["items"]] == [str(last_month_only), str(this_month)]
    assert global_board["items"][0]["monthly_points"] == 0  # stale month shown as 0


def test_me_has_no_monthly_rank_without_points_this_month(client: TestClient) -> None:
    user_id = uuid.uuid4()
    _post_score(client, user_id, 40, occurred_at=_previous_month_iso())

    client.app.dependency_overrides[get_token_payload] = lambda: {"sub": str(user_id)}
    data = client.get("/leaderboard/me").json()
    client.app.dependency_overrides.pop(get_token_payload, None)

    assert data["rank_global"] == 1
    assert data["rank_monthly"] is None
    assert data["monthly_points"] == 0


def test_future_timestamps_are_clamped(client: TestClient) -> None:
    far_future = (utcnow() + dt.timedelta(days=60)).isoformat()
    result = _post_score(client, uuid.uuid4(), 10, occurred_at=far_future)
    assert result["new_monthly_points"] == 10  # counted in the current month, not a future one


# --- snapshots -----------------------------------------------------------------------------


def test_snapshots_only_written_on_recalculate(client: TestClient, session_factory) -> None:
    for _ in range(3):
        _post_score(client, uuid.uuid4(), 10)
    assert asyncio.run(_count(session_factory, LeaderboardSnapshot)) == 0

    client.app.dependency_overrides[require_super_admin] = lambda: {"sub": str(uuid.uuid4())}
    assert client.post("/admin/leaderboard/recalculate").status_code == 200
    client.app.dependency_overrides.pop(require_super_admin, None)
    assert asyncio.run(_count(session_factory, LeaderboardSnapshot)) == 2


# --- RabbitMQ message parsing ----------------------------------------------------------------


def test_parse_message_with_event_id() -> None:
    event_id, user_id = uuid.uuid4(), uuid.uuid4()
    body = json.dumps(
        {"event_id": str(event_id), "user_id": str(user_id), "points": 12, "timestamp": "2026-12-01T10:00:00+00:00"}
    ).encode()
    event = parse_message(body)
    assert (event.event_id, event.user_id, event.points) == (event_id, user_id, 12)
    assert event.occurred_at == dt.datetime(2026, 12, 1, 10, tzinfo=dt.UTC)


def test_legacy_message_without_event_id_gets_a_stable_id() -> None:
    body = json.dumps({"user_id": str(uuid.uuid4()), "points": 5}).encode()
    assert parse_message(body).event_id == parse_message(body).event_id


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b"[1, 2]",
        json.dumps({"points": 5}).encode(),
        json.dumps({"user_id": "not-a-uuid", "points": 5}).encode(),
        json.dumps({"user_id": str(uuid.uuid4()), "points": -1}).encode(),
        json.dumps({"user_id": str(uuid.uuid4()), "points": True}).encode(),
        json.dumps({"user_id": str(uuid.uuid4()), "points": "5"}).encode(),
        json.dumps({"user_id": str(uuid.uuid4()), "points": 5, "activity_id": "nope"}).encode(),
        json.dumps({"user_id": str(uuid.uuid4()), "points": 5, "impact": [1]}).encode(),
        json.dumps({"user_id": str(uuid.uuid4()), "points": 5, "impact": {"co2_kg": -2}}).encode(),
        json.dumps({"user_id": str(uuid.uuid4()), "points": 5, "impact": {"co2_kg": "2"}}).encode(),
    ],
)
def test_invalid_messages_are_rejected(body: bytes) -> None:
    with pytest.raises(InvalidMessage):
        parse_message(body)
