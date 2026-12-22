from __future__ import annotations

import hashlib
import threading

from redis import Redis
from redis.exceptions import RedisError

from app.config_utils import ConfigMapper
from app.logging_config import get_logger

log = get_logger(__name__)

_client: Redis | None = None
_client_lock = threading.Lock()


def _get_client() -> Redis | None:
    """Provide a cached Redis client for rate limiting."""

    settings = ConfigMapper.get()
    url = settings.REDIS_URL
    if not url:
        return None

    global _client
    if _client is None:
        with _client_lock:
            if _client is None:
                _client = Redis.from_url(url, encoding="utf-8", decode_responses=True)
                log.info("Redis client initialised for rate limiting")
    return _client


def check_rate_limit(
    bucket: str,
    identifier: str,
    limit: int,
    window_seconds: int,
) -> int | None:
    """Track an action and return TTL when the rate limit is exceeded.

    Args:
        bucket: High level name of the action being tracked (e.g. "login").
        identifier: Unique value for the actor (e.g. user/IP tuple).
        limit: Number of allowed actions within the window.
        window_seconds: Window length in seconds.

    Returns:
        Optional[int]: Remaining seconds until the limit resets, or ``None`` when
            the request is allowed. When Redis is unavailable the request is
            allowed and ``None`` is returned.
    """

    client = _get_client()
    if client is None:
        return None

    # Identifiers often contain an email address: keep it out of Redis keys and logs.
    hashed = hashlib.sha256(identifier.encode("utf-8")).hexdigest()[:32]
    key = f"rl:{bucket}:{hashed}"

    try:
        with client.pipeline() as pipe:
            pipe.incr(key)
            pipe.expire(key, window_seconds, nx=True)
            attempts, _ = pipe.execute()

        attempts_int = int(attempts)
        if attempts_int <= limit:
            return None

        ttl = client.ttl(key)
        ttl_int = int(ttl) if ttl is not None else -2
        if ttl_int <= 0:
            ttl_int = window_seconds

        log.warning(
            "Rate limit exceeded",
            extra={
                "bucket": bucket,
                "identifier_hash": hashed,
                "attempts": attempts_int,
                "limit": limit,
                "window": window_seconds,
                "ttl": ttl_int,
            },
        )
        return ttl_int

    except RedisError as exc:
        log.warning(
            "Rate limiter unavailable; allowing request",
            extra={"bucket": bucket, "identifier_hash": hashed, "error": str(exc)},
        )
        return None
