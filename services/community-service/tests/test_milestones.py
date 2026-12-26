"""What everyone reached together (ADR 0014): GET /community/me/milestones."""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import socket
import uuid

import pytest
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisDown

from app import cache
from app.config_utils import ConfigMapper
from app.milestones import service
from tests.test_community import _event
from tests.test_user_data import _delete, _login

ME, OTHER = uuid.uuid4(), uuid.uuid4()
BIKE, WALK = uuid.uuid4(), uuid.uuid4()
START = dt.datetime(2026, 12, 1, 9, tzinfo=dt.UTC)
URL = "/community/me/milestones"
NOTHING = {"reached": [], "next": []}


@pytest.fixture
def add(client: TestClient):
    return lambda user, day, activity=BIKE, **impact: _event(
        client, user, activity, impact=impact, occurred_at=START + dt.timedelta(days=day))


@pytest.fixture
def get(client: TestClient):
    def _get(user: uuid.UUID = ME) -> dict:
        _login(client, user)
        response = client.get(URL)
        assert response.status_code == 200, response.text
        return response.json()

    return _get


def seen(body: dict) -> list[tuple]:
    return [(m["metric"], m["threshold"], m["reached_on"], m["you_were_part"]) for m in body["reached"]]


def test_thresholds_are_only_ever_added():
    """Nothing is stored, so changing or removing one takes a milestone from everyone who was part
    of it. Adding one is fine: add it here too."""
    assert service.THRESHOLDS == {
        "co2_kg": (100, 1000, 10_000, 100_000, 1_000_000), "trees": (100, 1000, 10_000, 100_000),
        "water_l": (10_000, 100_000, 1_000_000), "waste_kg": (100, 1000, 10_000),
    }


def test_reached_together_and_what_is_next(add, get):
    assert get() == NOTHING
    add(OTHER, 0, co2_kg=60)
    add(OTHER, 1, WALK, co2_kg=39.999)
    add(ME, 2, co2_kg=0.001, trees=0)  # exactly 100, over two activities
    add(OTHER, 3, co2_kg=900, water_l=10_000, trees=5)
    body = get()
    assert body == {
        "reached": [
            {"metric": "co2_kg", "threshold": 1000, "reached_on": "2026-12-04", "you_were_part": True},
            {"metric": "water_l", "threshold": 10_000, "reached_on": "2026-12-04", "you_were_part": False},
            {"metric": "co2_kg", "threshold": 100, "reached_on": "2026-12-03", "you_were_part": True},
        ],
        # Not waste_kg: nothing of it yet
        "next": [
            {"metric": "co2_kg", "threshold": 10_000, "total": 1000.0},
            {"metric": "trees", "threshold": 100, "total": 5.0},
            {"metric": "water_l", "threshold": 100_000, "total": 10_000.0},
        ],
    }
    assert get() == body and str(ME) not in str(body)


def test_nothing_is_next_once_all_are_reached(add, get, monkeypatch):
    monkeypatch.setitem(service.THRESHOLDS, "waste_kg", (100, 1000))
    add(OTHER, 0, waste_kg=5000)
    body = get()
    assert [m[:2] for m in seen(body)] == [("waste_kg", 1000), ("waste_kg", 100)] and body["next"] == []


def test_you_were_part_by_day_not_by_minute(add, get):
    add(OTHER, 0, trees=100)
    add(ME, 14.99 / 24, trees=1)  # 23:59 the same day, after it was reached
    assert seen(get()) == [("trees", 100, "2026-12-01", True)]
    late, without = uuid.uuid4(), uuid.uuid4()
    add(late, 15 / 24, trees=1)  # midnight
    assert seen(get(late)) == [("trees", 100, "2026-12-01", False)]
    add(without, 0, co2_kg=1)  # another metric
    assert seen(get(without)) == [("trees", 100, "2026-12-01", False)]


def test_a_delayed_event_keeps_the_milestone(add, get):
    add(OTHER, 0, trees=60)
    add(ME, 2, trees=60)
    assert seen(get()) == [("trees", 100, "2026-12-03", True)]
    add(OTHER, 1, trees=60)  # accepted before, arrived after: the known limit in ADR 0014
    assert seen(get()) == [("trees", 100, "2026-12-02", False)]


def test_after_account_deletion_only_their_part_is_gone(client, add, get):
    add(ME, 0, trees=100)
    assert seen(get()) == [("trees", 100, "2026-12-01", True)]
    assert _delete(client, ME).status_code == 204
    assert seen(get()) == [("trees", 100, "2026-12-01", False)]


class FakeRedis:
    def __init__(self) -> None:
        self.kept: dict[str, str] = {}
        self.ttl: list[int] = []

    async def get(self, key: str) -> str | None:
        return self.kept.get(key)

    async def set(self, key: str, value: str, ex: int) -> None:
        self.kept[key] = value
        self.ttl.append(ex)


class BrokenRedis:
    async def get(self, _key: str) -> None:
        raise RedisDown("down")

    async def set(self, *_args, **_kwargs) -> None:
        raise RedisDown("down")


class UnreadableRedis(BrokenRedis):
    async def get(self, _key: str) -> str:
        return "[1"


@pytest.fixture
def redis(monkeypatch):
    def use(client) -> None:
        async def _client():
            return client

        monkeypatch.setattr(service, "get_cache_client", _client)

    return use


def test_with_redis_the_shared_part_is_kept_a_minute_and_yours_never(add, get, redis):
    fake = FakeRedis()
    redis(fake)
    add(OTHER, 0, trees=100)
    first = get()
    assert seen(first) == [("trees", 100, "2026-12-01", False)]
    assert list(fake.kept) == [service.CACHE_KEY] and fake.ttl == [60]
    assert "part" not in fake.kept[service.CACHE_KEY] and str(ME) not in str(fake.kept)

    add(ME, 0, trees=900)
    after = get()  # the total is the kept one, my part is as of now
    assert after["next"] == first["next"] and seen(after) == [("trees", 100, "2026-12-01", True)]
    fake.kept.clear()
    assert [m[:2] for m in seen(get())] == [("trees", 1000), ("trees", 100)]


@pytest.mark.parametrize("broken", [None, BrokenRedis(), UnreadableRedis()])
def test_without_redis_nothing_is_kept_in_the_process(add, get, redis, broken):
    redis(broken)
    add(OTHER, 0, trees=99)
    assert seen(get()) == [] and service.CACHE_KEY not in cache._memory_cache
    add(OTHER, 0, trees=1)
    assert seen(get()) == [("trees", 100, "2026-12-01", False)]


@pytest.mark.parametrize("kept", [{}, [], {"trees": 5}, {"trees": [100, {"100": "2026-12-01"}]}, "older thresholds"])
def test_a_copy_that_does_not_fit_is_computed_again(add, get, redis, monkeypatch, kept):
    fake = FakeRedis()
    redis(fake)
    add(OTHER, 0, trees=1500)
    with monkeypatch.context() as older:
        older.setitem(service.THRESHOLDS, "trees", (100, 10_000))
        assert [m[:2] for m in seen(get())] == [("trees", 100)]
    if kept != "older thresholds":
        fake.kept[service.CACHE_KEY] = json.dumps(kept)
    body = get()
    assert [m[:2] for m in seen(body)] == [("trees", 1000), ("trees", 100)]
    assert body["next"] == [{"metric": "trees", "threshold": 10_000, "total": 1500.0}]


def test_a_redis_that_never_answers_leaves_no_client_behind(add, get, monkeypatch):
    add(OTHER, 0, trees=100)
    monkeypatch.setattr(cache, "_redis_client", None)
    monkeypatch.setattr(service, "REDIS_TIMEOUT_SECONDS", 0.05)  # before the client's own: cancels its ping
    with socket.create_server(("127.0.0.1", 0)) as silent:  # connects, says nothing
        monkeypatch.setattr(ConfigMapper.get(), "REDIS_URL", f"redis://127.0.0.1:{silent.getsockname()[1]}")
        assert seen(get()) == [("trees", 100, "2026-12-01", False)]
        assert cache._redis_client is None
        monkeypatch.setattr(cache, "_memory_cache", {})
        asyncio.run(cache.cache_set("board", [1], 60))
        assert asyncio.run(cache.cache_get("board")) is None and cache._memory_cache == {}


def test_it_needs_a_login(client: TestClient):
    _login(client, None)
    assert client.get(URL).status_code == 401
