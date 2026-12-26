"""FallbackRateLimiter: Redis missing, down, hanging or back never fails or holds up a request."""

from __future__ import annotations

import asyncio
import time

import pytest
from fastapi import HTTPException
from redis.exceptions import ConnectionError as RedisConnectionError

from eco_common import rate_limit
from eco_common.rate_limit import FallbackRateLimiter, SlidingWindowRateLimiter

URL = "redis://:s3cret-password@127.0.0.1:1/0"
REFUSED = "refused"


class Clock:
    now = 1000.0

    def monotonic(self) -> float:
        return self.now

    time = monotonic


@pytest.fixture()
def clock(monkeypatch) -> Clock:
    fake = Clock()
    monkeypatch.setattr(rate_limit, "time", fake)
    return fake


@pytest.fixture()
def redis(monkeypatch):
    class FakeRedis:
        answer: int | Exception = 1
        keys: list[str] = []

        async def eval(self, _script, _count, key, *_args) -> int:
            self.keys.append(key)
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer

    fake = FakeRedis()
    fake.keys = []
    monkeypatch.setattr(rate_limit.Redis, "from_url", lambda *_a, **_k: fake)
    return fake


def _limiter(url: str | None = URL, limit: int = 2) -> FallbackRateLimiter:
    return FallbackRateLimiter(url, limit=limit, window_seconds=60, namespace="things")


async def _hits(limiter, count: int, key: str = "someone") -> list[str | None]:
    """None for each allowed hit, else its Retry-After."""
    answers: list[str | None] = []
    for _ in range(count):
        try:
            await limiter.hit(key)
            answers.append(None)
        except HTTPException as exc:
            assert exc.status_code == 429
            answers.append(exc.headers["Retry-After"])
    return answers


@pytest.mark.asyncio
async def test_without_redis_it_limits_here_and_says_when_to_retry(clock):
    limiter = _limiter(None)
    assert await _hits(limiter, 1) == [None]
    clock.now += 20.5
    assert await _hits(limiter, 2) == [None, "40"]
    assert await _hits(limiter, 1, "someone else") == [None]
    clock.now += 40  # the first hit has left the window
    assert await _hits(limiter, 2) == [None, "20"]


@pytest.mark.asyncio
async def test_redis_decides_when_it_answers_and_never_sees_the_key(redis):
    limiter = _limiter(limit=1)
    assert await _hits(limiter, 3) == [None] * 3  # not counted here too
    redis.answer = -4200
    assert await _hits(limiter, 1) == ["5"]
    assert len(redis.keys) == 4 and all(k.startswith("things:") and "someone" not in k for k in redis.keys)


@pytest.mark.asyncio
async def test_down_it_limits_here_and_one_request_tries_again_after_a_pause(redis, clock, caplog):
    limiter = _limiter()
    redis.answer = RedisConnectionError(f"cannot connect to {URL}")
    assert await _hits(limiter, 3) == [None, None, "60"]
    assert len(redis.keys) == 1
    for _ in range(10):  # 50 s: still one warning
        clock.now += rate_limit.REDIS_RETRY_SECONDS
        await asyncio.gather(*(_hits(limiter, 1, f"p{i}") for i in range(5)))
    assert len(redis.keys) == 11
    (warning,) = [r for r in caplog.records if r.levelname == "WARNING"]
    assert warning.error == "ConnectionError"
    assert not any("s3cret" in str(vars(r)) for r in caplog.records)

    redis.answer = 1
    clock.now += rate_limit.REDIS_RETRY_SECONDS
    assert await _hits(limiter, 5) == [None] * 5
    assert len(redis.keys) == 16


@pytest.mark.asyncio
@pytest.mark.parametrize("url", [URL, "not a redis url"])
async def test_a_dead_port_or_a_wrong_url_still_limits(url):
    answers = await _hits(_limiter(url), 3)
    assert answers[:2] == [None, None] and answers[2] is not None


@pytest.mark.asyncio
async def test_a_hanging_redis_costs_one_short_wait(monkeypatch):
    monkeypatch.setattr(rate_limit, "REDIS_TIMEOUT_SECONDS", 0.2)
    release = asyncio.Event()

    async def silent(_reader, writer) -> None:
        await release.wait()
        writer.close()

    server = await asyncio.start_server(silent, "127.0.0.1", 0)
    try:
        limiter = _limiter(f"redis://127.0.0.1:{server.sockets[0].getsockname()[1]}/0")
        started = time.monotonic()
        answers = await _hits(limiter, 20)
        elapsed = time.monotonic() - started
    finally:
        release.set()
        server.close()
    assert answers[:2] == [None, None] and None not in answers[2:]
    assert 0.2 <= elapsed < 2


@pytest.mark.asyncio
async def test_memory_is_bounded_and_keeps_who_was_seen_last():
    limiter = SlidingWindowRateLimiter(limit=1, window_seconds=60, max_keys=3)
    assert await _hits(limiter, 1, "busy") == [None]
    for i in range(20):
        await _hits(limiter, 1, f"other-{i}")
        assert await _hits(limiter, 1, "busy") != [None]
        assert len(limiter._requests) <= 3
