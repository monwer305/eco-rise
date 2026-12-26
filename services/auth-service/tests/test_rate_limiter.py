"""Rate limits hold with Redis, without it, and while it fails (known issue #8). No real Redis:
a fake that answers like one, a closed port, and a socket that accepts and never replies."""

from __future__ import annotations

import socket
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError

from app.utils import rate_limiter
from app.utils.rate_limiter import MemoryWindows, check_rate_limit

URL = "redis://:s3cret-password@127.0.0.1:1/0"


@pytest.fixture()
def clock(monkeypatch):
    """time.monotonic as the limiter sees it, moved by hand."""

    class Clock:
        now = 1000.0

        def monotonic(self) -> float:
            return self.now

    fake = Clock()
    monkeypatch.setattr(rate_limiter, "time", fake)
    return fake


class FakeRedis:
    def __init__(self, clock) -> None:
        self.clock, self.up, self.calls = clock, True, 0
        self.data: dict[str, list[float]] = {}

    def pipeline(self):
        return self

    __enter__ = pipeline

    def __exit__(self, *_) -> None:
        pass

    def incr(self, key: str):
        self.key = key
        return self

    def expire(self, _key: str, seconds: int, nx: bool):
        self.window = seconds
        return self

    def pttl(self, _key: str):
        return self

    def execute(self) -> list[int]:
        self.calls += 1
        if not self.up:
            raise RedisConnectionError(f"Error connecting to {URL}")
        now = self.clock.now
        entry = self.data.get(self.key)
        if entry is None or entry[1] <= now:
            entry = self.data[self.key] = [0, now + self.window]
        entry[0] += 1
        return [int(entry[0]), 1, int((entry[1] - now) * 1000)]


@pytest.fixture()
def redis(monkeypatch, test_settings, clock) -> FakeRedis:
    fake = FakeRedis(clock)
    monkeypatch.setattr(test_settings, "REDIS_URL", URL)
    monkeypatch.setattr(rate_limiter._SharedWindows, "_redis", lambda self, url: fake)
    return fake


def _hits(count: int, who: str = "me", limit: int = 3) -> list[int | None]:
    return [check_rate_limit("login", who, limit, 60) for _ in range(count)]


def test_without_redis_the_limit_holds_until_the_window_ends(clock):
    assert _hits(3) == [None] * 3
    clock.now += 20.5
    assert _hits(2) == [40, 40]
    assert _hits(1, who="someone else") == [None]
    assert check_rate_limit("forgot-password", "me", 3, 60) is None  # each action has its own count
    clock.now += 39.5
    assert _hits(4) == [None, None, None, 60]


def test_login_is_limited_without_redis(client: TestClient, test_settings):
    body = {"email": "nobody@example.com", "password": "Wrong!Pass1"}
    codes = [client.post("/auth/login", json=body).status_code for _ in range(test_settings.RATE_LIMIT_LOGIN_REQUESTS)]
    assert set(codes) == {401}
    refused = client.post("/auth/login", json=body)
    assert refused.status_code == 429 and 1 <= int(refused.headers["Retry-After"]) <= 60


def test_with_redis_its_count_and_ttl_decide(redis, clock):
    assert _hits(2) == [None, None]
    next(iter(redis.data.values()))[0] += 1  # a hit through another process
    clock.now += 10
    assert _hits(1) == [50]
    assert all("me" not in key.split(":") for key in redis.data)
    clock.now += 50
    assert _hits(1) == [None]


def test_an_outage_keeps_the_count_in_both_directions(redis, clock):
    assert _hits(2) == [None, None]
    redis.up = False
    assert _hits(2) == [None, 60]  # goes on from Redis's count
    redis.up, redis.data = True, {}  # restarted empty
    clock.now += rate_limiter.RETRY_SECONDS
    assert _hits(1, who="someone else") == [None]
    assert redis.data
    assert _hits(2) == [55, 55]  # the hits before and during the outage still count
    clock.now += 60
    assert _hits(3) == [None] * 3


def test_an_emptied_redis_gives_no_fresh_allowance(redis, clock):
    assert _hits(2) == [None, None]
    clock.now += 10
    redis.data = {}
    assert _hits(2) == [None, 50]
    clock.now += 50  # the old window ended; Redis's new one has counted 2 so far
    assert _hits(2) == [None, 10]


def test_a_new_redis_window_starts_from_zero(redis, clock):
    redis.up = False
    assert _hits(1) == [None]  # counted here until t=60
    redis.up = True
    key = f"rl:login:{rate_limiter.hashlib.sha256(b'me').hexdigest()[:32]}"
    redis.data = {key: [1, clock.now + 20]}  # another process began Redis's window earlier
    clock.now += rate_limiter.RETRY_SECONDS
    assert _hits(1) == [None]
    clock.now += 16  # it ended on time: its count is over, only the outage's hit is added
    assert _hits(3) == [None, None, 39]


def test_the_last_moment_of_a_window_is_not_a_whole_new_one(redis, clock):
    assert _hits(4) == [None, None, None, 60]
    clock.now += 59.7
    assert _hits(1) == [1]
    clock.now += 0.3
    assert _hits(3) == [None] * 3


def test_answers_out_of_order_do_not_lose_or_double_hits():
    windows = MemoryWindows()
    assert [windows.hit("login", "me", 9, 60, shared=(n, 60.0))[0] for n in (1, 3, 2, 4)] == [1, 3, 3, 4]


def test_after_a_failure_redis_is_tried_again_only_after_a_pause(redis, clock):
    redis.up = False
    _hits(5)
    assert redis.calls == 1
    clock.now += rate_limiter.RETRY_SECONDS
    _hits(5)
    assert redis.calls == 2
    redis.up = True
    clock.now += rate_limiter.RETRY_SECONDS
    _hits(5)
    assert redis.calls == 7


def test_the_warning_is_rare_and_never_shows_the_url(redis, clock, caplog):
    redis.up = False
    for _ in range(11):  # 55 s
        _hits(3, limit=100)
        clock.now += rate_limiter.RETRY_SECONDS
    (record,) = [r for r in caplog.records if "Redis" in r.getMessage()]
    assert record.levelname == "WARNING" and record.error == "ConnectionError"
    assert "s3cret" not in caplog.text and not any("s3cret" in str(vars(r)) for r in caplog.records)


@pytest.mark.parametrize("url", [URL, "not a redis url: s3cret"])
def test_an_unreachable_or_wrong_url_still_limits(monkeypatch, test_settings, caplog, url):
    monkeypatch.setattr(test_settings, "REDIS_URL", url)
    results = _hits(4)
    assert results[:3] == [None] * 3 and results[3] is not None
    assert not any("s3cret" in str(vars(r)) for r in caplog.records)


def test_a_hanging_redis_costs_one_short_wait(monkeypatch, test_settings):
    with socket.create_server(("127.0.0.1", 0)) as silent:
        monkeypatch.setattr(test_settings, "REDIS_URL", f"redis://127.0.0.1:{silent.getsockname()[1]}/0")
        monkeypatch.setattr(rate_limiter, "REDIS_TIMEOUT_SECONDS", 0.2)
        started = time.monotonic()
        results = _hits(20)
        elapsed = time.monotonic() - started
    assert results[:3] == [None] * 3 and None not in results[3:]
    assert 0.2 <= elapsed < 2


def test_threads_never_get_more_than_the_limit():
    with ThreadPoolExecutor(16) as pool:
        results = list(pool.map(lambda _: check_rate_limit("login", "me", 50, 60), range(400)))
    assert results.count(None) == 50


def test_memory_is_bounded_and_a_flood_does_not_free_who_is_blocked(clock):
    windows = MemoryWindows(max_per_bucket=100)
    for _ in range(3):
        windows.hit("login", "attacker", 3, 60)
    for i in range(1000):
        windows.hit("login", f"made-up-{i}", 3, 60)
        assert len(windows._buckets["login"]) <= 100
    assert windows.hit("login", "attacker", 3, 60)[0] == 4
    assert windows.hit("login", "made-up-0", 3, 60)[0] == 1  # forgotten

    for i in range(1000):  # everyone blocked: still bounded, the newest are kept
        for _ in range(3):
            count, _ttl = windows.hit("login", f"blocked-{i}", 3, 60)
        assert count == 3 and len(windows._buckets["login"]) <= 100

    clock.now += 60
    windows.hit("login", "later", 3, 60)
    assert list(windows._buckets["login"]) == ["later"]
