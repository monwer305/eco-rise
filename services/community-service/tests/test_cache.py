"""The boards' cache while Redis is away: slower at worst, never an error, never this process's memory."""

from __future__ import annotations

import socket
import uuid

import pytest
from fastapi.testclient import TestClient
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisDown

from app import cache
from app.config_utils import ConfigMapper
from tests.test_community import _event
from tests.test_user_data import _delete

ME, OTHER = uuid.uuid4(), uuid.uuid4()
SECRET = "fakepass"


class FlakyRedis:
    """Connected; ``down`` makes every command fail, as a client does whose server went away."""

    def __init__(self) -> None:
        self.kept: dict[str, str] = {}
        self.ttl: set[int] = set()
        self.down = False

    def _answer(self) -> None:
        if self.down:
            raise RedisDown(f"Error connecting to {SECRET}@redis")

    async def get(self, key: str) -> str | None:
        self._answer()
        return self.kept.get(key)

    async def set(self, key: str, value: str, ex: int) -> None:
        self._answer()
        self.kept[key] = value
        self.ttl.add(ex)

    async def delete(self, *keys: str) -> None:
        self._answer()
        for key in keys:
            self.kept.pop(key, None)


@pytest.fixture
def connected(monkeypatch):
    def use(client) -> None:
        monkeypatch.setattr(ConfigMapper.get(), "REDIS_URL", "redis://redis")
        monkeypatch.setattr(cache, "_redis_client", client)
        monkeypatch.setattr(cache, "_memory_cache", {})

    return use


def board(client: TestClient, name: str = "global") -> list[int]:
    # An error as the 500 people would get, not raised here
    response = TestClient(client.app, raise_server_exceptions=False).get(f"/leaderboard/{name}")
    assert response.status_code == 200, response.text
    return [entry["total_points"] for entry in response.json()["items"]]


def log_messages(caplog) -> str:
    return str([record.__dict__ for record in caplog.records if record.name.startswith("app")])


def test_boards_go_on_without_redis_and_use_it_again_when_it_is_back(client, connected, caplog):
    redis = FlakyRedis()
    connected(redis)
    _event(client, ME, uuid.uuid4(), points=5)
    assert board(client) == board(client, "monthly") == [5] and len(redis.kept) == 2

    redis.down = True
    _event(client, OTHER, uuid.uuid4(), points=9)  # its clear fails, the points are in
    assert board(client) == board(client, "monthly") == [9, 5]
    assert cache._memory_cache == {}  # a copy here couldn't be cleared by the other replicas
    logged = log_messages(caplog)
    assert "ConnectionError" in logged and SECRET not in logged

    redis.down = False
    # What it kept is stale, for no longer than its TTL: a missed clear is not made up for
    assert board(client) == [5] and redis.ttl == {ConfigMapper.get().CACHE_TTL_SECONDS}
    redis.kept.clear()
    assert board(client) == [9, 5] and len(redis.kept) == 1


def test_account_deletion_does_not_need_redis(client, connected):
    redis = FlakyRedis()
    connected(redis)
    _event(client, ME, uuid.uuid4(), points=5)
    redis.down = True
    assert _delete(client, ME).status_code == 204
    assert board(client) == []


def test_a_redis_that_stops_answering_is_a_miss(client, connected):
    _event(client, ME, uuid.uuid4(), points=5)
    with socket.create_server(("127.0.0.1", 0)) as silent:  # connects, says nothing
        connected(Redis.from_url(f"redis://127.0.0.1:{silent.getsockname()[1]}", socket_timeout=0.05))
        assert board(client) == [5]


def test_a_malformed_url_costs_the_cache_only_and_is_not_logged(client, connected, monkeypatch, caplog):
    connected(None)
    # As with a password that has an unescaped "#": the parser's error quotes a part of it
    monkeypatch.setattr(ConfigMapper.get(), "REDIS_URL", f"redis://user:{SECRET}#more@redis:6379")
    _event(client, ME, uuid.uuid4(), points=5)
    assert board(client) == [5] and cache._memory_cache == {}
    logged = log_messages(caplog)
    assert "ValueError" in logged and SECRET not in logged
