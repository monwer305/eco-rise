"""Rate limits (login, forgot-password, verification emails, uploads, account deletion).

Fixed windows, counted in Redis (shared by every process) when it answers. Without ``REDIS_URL``, or
while Redis is down or slow, they are counted in this process with the same limit and window
(known issue #8), so the limits never switch off.

- The count Redis last gave is kept here too. Hits counted here during an outage, and a count that
  Redis lost by restarting empty, are added to its answers until their window ends: neither gives
  a fresh allowance for what this process has seen.
- A failed call costs at most the timeouts below. After one, everyone counts here for
  ``RETRY_SECONDS``; then a single request tries Redis again.
"""

from __future__ import annotations

import hashlib
import math
import threading
import time
from dataclasses import dataclass
from itertools import chain, islice

from redis import Redis

from app.config_utils import ConfigMapper
from app.logging_config import get_logger

log = get_logger(__name__)

REDIS_TIMEOUT_SECONDS = 0.5  # to connect, and for each read
RETRY_SECONDS = 5.0
WARN_EVERY_SECONDS = 60.0
CLOCK_SLACK_SECONDS = 1.0  # more than an answer can be late by: the same window, not a new one
MAX_PER_BUCKET = 10_000  # windows remembered per kind of action (a few MB each at most)


@dataclass(slots=True)
class _Window:
    expires_at: float
    shared: int = 0  # Redis's last count
    shared_ends_at: float = -math.inf  # when Redis's window ends
    local: int = 0  # hits Redis doesn't know about
    blocked: bool = False


class MemoryWindows:
    """Counters in this process; thread safe and bounded."""

    def __init__(self, max_per_bucket: int = MAX_PER_BUCKET) -> None:
        self._max = max_per_bucket
        self._lock = threading.Lock()
        self._buckets: dict[str, dict[str, _Window]] = {}

    def hit(
        self, bucket: str, key: str, limit: int, window_seconds: int, shared: tuple[int, float] | None = None
    ) -> tuple[int, int]:
        """Count one action; returns (count, seconds until the window ends). ``shared`` is
        Redis's (count, seconds left) when it counted this one, None when it couldn't."""
        now = time.monotonic()
        with self._lock:
            windows = self._buckets.setdefault(bucket, {})
            window = windows.get(key)
            if window is None or window.expires_at <= now:
                windows.pop(key, None)  # re-added at the end: the oldest stay in front
                self._make_room(windows, now)
                window = windows[key] = _Window(expires_at=now + window_seconds)
            if shared is None:
                window.local += 1
            else:
                attempts, ends_at = shared[0], now + shared[1]
                if ends_at > window.shared_ends_at + CLOCK_SLACK_SECONDS:  # Redis began a new window
                    if window.shared_ends_at > now + CLOCK_SLACK_SECONDS:  # too early: it lost the old one
                        window.local += window.shared
                    window.shared, window.shared_ends_at = attempts, ends_at
                else:  # answers can arrive out of order
                    window.shared = max(window.shared, attempts)
                if not window.local:  # else keep the end of the window those hits belong to
                    window.expires_at = window.shared_ends_at
            count = window.shared + window.local
            window.blocked = count >= limit
            return count, max(1, math.ceil(window.expires_at - now))

    def _make_room(self, windows: dict[str, _Window], now: float) -> None:
        """Drop ended windows; if still full, a tenth: the oldest with tries left first, those
        that used up their limit last. So flooding a bucket with made-up identifiers mostly pushes
        out other made-up ones, not the counter that is blocking the attacker."""
        while windows and windows[oldest := next(iter(windows))].expires_at <= now:
            del windows[oldest]
        if len(windows) < self._max:
            return
        free = (key for key, window in windows.items() if not window.blocked)
        blocked = (key for key, window in windows.items() if window.blocked)
        for key in list(islice(chain(free, blocked), max(1, self._max // 10))):
            del windows[key]


class _SharedWindows:
    """The same counters in Redis, skipped for a while after a failure."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._client: tuple[str, Redis] | None = None
        self._down = False
        self._retry_at = 0.0
        self._warned_at = -math.inf

    def hit(self, url: str, key: str, window_seconds: int) -> tuple[int, float] | None:
        """(count, seconds left), or None when Redis can't say."""
        with self._lock:
            if self._down:
                if time.monotonic() < self._retry_at:
                    return None
                self._retry_at = time.monotonic() + RETRY_SECONDS  # only this request tries
        try:
            with self._redis(url).pipeline() as pipe:
                # PTTL: TTL is rounded, down to 0 for a live key.
                attempts, _, left_ms = pipe.incr(key).expire(key, window_seconds, nx=True).pttl(key).execute()
        except Exception as exc:  # pylint: disable=broad-except  # whatever is wrong with Redis, count here
            self._failed(exc)
            return None
        if self._down:
            with self._lock:
                self._down = False
            log.info("Redis answers again; rate limits are shared")
        return int(attempts), left_ms / 1000 if left_ms >= 0 else window_seconds

    def _redis(self, url: str) -> Redis:
        with self._lock:
            if self._client is None or self._client[0] != url:
                self._client = (url, Redis.from_url(
                    url, socket_timeout=REDIS_TIMEOUT_SECONDS, socket_connect_timeout=REDIS_TIMEOUT_SECONDS
                ))
            return self._client[1]

    def _failed(self, exc: Exception) -> None:
        now = time.monotonic()
        with self._lock:
            self._down, self._retry_at = True, now + RETRY_SECONDS
            if now - self._warned_at < WARN_EVERY_SECONDS:
                return
            self._warned_at = now
        # Only the type: a message can quote the URL, and that can hold a password.
        log.warning("Redis unavailable; rate limits count in this process", extra={"error": type(exc).__name__})


_memory = MemoryWindows()
_shared = _SharedWindows()


def reset() -> None:
    """Forget every counter and what is known about Redis (tests)."""
    global _memory, _shared
    _memory, _shared = MemoryWindows(), _SharedWindows()


def check_rate_limit(bucket: str, identifier: str, limit: int, window_seconds: int) -> int | None:
    """Count one action; None when it's allowed, else the seconds until the limit resets.

    Args:
        bucket: Name of the action (e.g. "login"); a fixed set, never user input.
        identifier: Who does it (e.g. IP and email); only its hash is kept.
        limit: Actions allowed within the window.
        window_seconds: Window length in seconds.
    """
    # Identifiers often contain an email address: keep it out of Redis keys, memory and logs.
    hashed = hashlib.sha256(identifier.encode("utf-8")).hexdigest()[:32]
    url = ConfigMapper.get().REDIS_URL
    shared = _shared.hit(url, f"rl:{bucket}:{hashed}", window_seconds) if url else None
    attempts, ttl = _memory.hit(bucket, hashed, limit, window_seconds, shared)
    if attempts <= limit:
        return None
    if shared is not None and shared[0] > limit:
        ttl = max(1, math.ceil(shared[1]))
    log.warning(
        "Rate limit exceeded",
        extra={
            "bucket": bucket,
            "identifier_hash": hashed,
            "attempts": attempts,
            "limit": limit,
            "window": window_seconds,
            "ttl": ttl,
        },
    )
    return ttl
