"""GET /community/recent: groups of people who did the same activity lately, never individuals."""

from __future__ import annotations

import datetime as dt
import re
import uuid

import pytest
from fastapi.testclient import TestClient

from app.models import utcnow
from app.services import recent
from tests.test_community import _event
from tests.test_user_data import _delete

BIKE = uuid.UUID("00000000-0000-0000-0000-00000000000b")
TREES = uuid.UUID("00000000-0000-0000-0000-00000000000a")


def _ago(minutes: float, now: dt.datetime | None = None) -> dt.datetime:
    return (now or utcnow()) - dt.timedelta(minutes=minutes)


def _crowd(
    client: TestClient, activity: uuid.UUID, people: int, minutes_ago: float
) -> list[uuid.UUID]:
    users = [uuid.uuid4() for _ in range(people)]
    for user in users:
        _event(client, user, activity, occurred_at=_ago(minutes_ago))
    return users


def _recent(client: TestClient, **params) -> dict:
    response = client.get("/community/recent", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_groups_below_the_minimum_crowd_are_hidden(client: TestClient) -> None:
    _crowd(client, BIKE, 2, 30)
    _crowd(client, TREES, 3, 30)
    assert _recent(client)["items"] == [
        {"activity_id": str(TREES), "people": 3, "window": "last_hour"}
    ]


def test_one_person_logging_many_times_counts_once(client: TestClient) -> None:
    alice, bob = uuid.uuid4(), uuid.uuid4()
    for minutes in (20, 30, 40, 50):
        _event(client, alice, BIKE, occurred_at=_ago(minutes))
    _event(client, bob, BIKE, occurred_at=_ago(20))
    assert _recent(client)["items"] == []  # 2 people, 5 logs
    _crowd(client, BIKE, 1, 25)
    assert _recent(client)["items"] == []  # cached for 60 s
    recent.clear_cache()
    assert _recent(client)["items"] == [
        {"activity_id": str(BIKE), "people": 3, "window": "last_hour"}
    ]


def test_the_last_ten_minutes_are_left_out(client: TestClient) -> None:
    _crowd(client, BIKE, 3, 5)
    _crowd(client, TREES, 2, 5)
    _crowd(client, TREES, 1, 15)
    assert (
        _recent(client)["items"] == []
    )  # 3 bikes too new; only 1 tree person old enough


@pytest.mark.asyncio
async def test_window_boundaries(client: TestClient, session_factory) -> None:
    now = utcnow().replace(microsecond=0)
    ages = {  # minutes old -> window it lands in (None: not shown)
        9.99: None,
        10: "last_hour",
        69.99: "last_hour",
        70: "earlier",
        24 * 60 - 0.01: "earlier",
        24 * 60: None,
    }
    activities = {age: uuid.UUID(int=i + 1) for i, age in enumerate(ages)}
    for age, activity in activities.items():
        for _ in range(3):
            _event(client, uuid.uuid4(), activity, occurred_at=_ago(age, now))
    async with session_factory() as session:
        found = await recent.recent_groups(session, now)
    shown = {g.activity_id: g.window for g in found}
    assert shown == {activities[a]: w for a, w in ages.items() if w}
    # last_hour first, then earlier; by activity_id inside a window
    assert [g.window for g in found] == ["last_hour", "last_hour", "earlier", "earlier"]


def test_order_is_window_then_activity_never_count(client: TestClient) -> None:
    _crowd(client, BIKE, 5, 90)
    _crowd(client, TREES, 3, 90)
    _crowd(client, BIKE, 3, 20)
    _crowd(client, TREES, 4, 20)
    assert _recent(client)["items"] == [
        {"activity_id": str(TREES), "people": 4, "window": "last_hour"},
        {"activity_id": str(BIKE), "people": 3, "window": "last_hour"},
        {"activity_id": str(TREES), "people": 3, "window": "earlier"},
        {"activity_id": str(BIKE), "people": 5, "window": "earlier"},
    ]


def test_same_person_counts_in_each_window(client: TestClient) -> None:
    users = _crowd(client, BIKE, 3, 20)
    for user in users:
        _event(client, user, BIKE, occurred_at=_ago(120))
    assert [i["window"] for i in _recent(client)["items"]] == ["last_hour", "earlier"]


def test_a_deleted_persons_events_still_count_once_and_link_to_nobody(
    client: TestClient,
) -> None:
    alice, bob, carol = _crowd(client, BIKE, 3, 30)
    _event(client, alice, BIKE, occurred_at=_ago(40))
    assert _delete(client, alice).status_code == 204
    response = client.get("/community/recent")
    assert response.json()["items"] == [
        {"activity_id": str(BIKE), "people": 3, "window": "last_hour"}
    ]
    assert not any(str(u) in response.text for u in (alice, bob, carol))


def test_response_has_counts_only(client: TestClient) -> None:
    users = _crowd(client, BIKE, 3, 30)
    response = client.get("/community/recent")
    body = response.json()
    assert set(body) == {"items", "total", "limit", "offset"}
    assert body["total"] == 1 and body["limit"] == 10 and body["offset"] == 0
    assert set(body["items"][0]) == {"activity_id", "people", "window"}
    text = response.text
    assert not any(str(u) in text for u in users)
    assert not re.search(r"\d{4}-\d{2}-\d{2}|\d{2}:\d{2}", text)  # no dates or times


def test_limit_and_total(client: TestClient) -> None:
    for i in range(25):
        activity = uuid.UUID(int=i + 1)
        for _ in range(3):
            _event(client, uuid.uuid4(), activity, occurred_at=_ago(30))
    assert _recent(client)["total"] == 10
    body = _recent(client, limit=20)
    assert body["total"] == 20 and len(body["items"]) == 20 and body["limit"] == 20
    assert [i["activity_id"] for i in body["items"]] == [
        str(uuid.UUID(int=i + 1)) for i in range(20)
    ]
    assert _recent(client, limit=1)["items"][0]["activity_id"] == str(uuid.UUID(int=1))


@pytest.mark.parametrize("limit", ["0", "21", "-1", "ten", "1.5"])
def test_limit_is_validated(client: TestClient, limit: str) -> None:
    response = client.get("/community/recent", params={"limit": limit})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_minimum_crowd_is_a_setting(client: TestClient, monkeypatch) -> None:
    from app.config_utils import ConfigMapper

    _crowd(client, BIKE, 2, 30)
    monkeypatch.setattr(ConfigMapper.get(), "COMMUNITY_RECENT_MIN_PEOPLE", 2)
    assert _recent(client)["items"] == [
        {"activity_id": str(BIKE), "people": 2, "window": "last_hour"}
    ]


def test_events_without_an_activity_are_ignored(client: TestClient) -> None:
    for _ in range(3):
        _event(client, uuid.uuid4(), None, occurred_at=_ago(30))
    assert _recent(client)["items"] == []


@pytest.mark.asyncio
async def test_a_failed_query_is_not_cached(
    client: TestClient, session_factory, monkeypatch
) -> None:
    _crowd(client, BIKE, 3, 30)
    real = recent.recent_groups

    async def broken(session, now=None):
        raise RuntimeError("database down")

    monkeypatch.setattr(recent, "recent_groups", broken)
    async with session_factory() as session:
        with pytest.raises(RuntimeError):
            await recent.cached_recent_groups(session, 10)
        monkeypatch.setattr(recent, "recent_groups", real)
        found = await recent.cached_recent_groups(session, 10)
    assert [g.activity_id for g in found] == [BIKE]
