"""Names of people who share a circle, whatever their visibility (ADR 0013).

Only for the caller and people they share a circle with now, with one exception: the invite
preview shows a circle's owner to someone holding a live code. Leaderboards use
``services/profiles.py``, which names public people only; the two never share a cache. Ids and
names are never logged, so a failure is logged by its type alone: an exception's text can quote
what it choked on.
"""

from __future__ import annotations

import time
from collections.abc import Iterable
from uuid import UUID

import httpx

from eco_common.request_id import request_id_headers
from app.config_utils import ConfigMapper
from app.logging_config import get_logger

log = get_logger(__name__)

BATCH = 200  # auth-service refuses more ids in one request
CACHE_SECONDS = 30
MAX_CACHED = 10_000

_cache: dict[UUID, tuple[float, str]] = {}  # oldest first: every entry lives equally long


class NamesUnavailable(Exception):
    """auth-service didn't answer, or answered something else."""


def clear_cache() -> None:
    _cache.clear()


async def names(user_ids: Iterable[UUID]) -> dict[UUID, str]:
    """{user_id: name} for the active people among ``user_ids`` who have one."""
    now = time.monotonic()
    found: dict[UUID, str] = {}
    missing: list[UUID] = []
    for user_id in dict.fromkeys(user_ids):
        hit = _cache.get(user_id)
        if hit is not None and hit[0] > now:
            found[user_id] = hit[1]
        else:
            missing.append(user_id)
    if missing:
        fetched = await _fetch(missing)
        # People without a name aren't cached: whoever sets one can go on at once.
        for user_id, name in fetched.items():
            _cache.pop(user_id, None)
            _cache[user_id] = (now + CACHE_SECONDS, name)
        while len(_cache) > MAX_CACHED:
            del _cache[next(iter(_cache))]
        found.update(fetched)
    return found


async def _fetch(user_ids: list[UUID]) -> dict[UUID, str]:
    settings = ConfigMapper.get()
    if not settings.AUTH_SERVICE_URL:
        raise NamesUnavailable("AUTH_SERVICE_URL is not set")
    url = f"{settings.AUTH_SERVICE_URL.rstrip('/')}/internal/users/names"
    headers = {"X-Internal-Secret": settings.INTERNAL_SECRET, **request_id_headers()}
    fetched: dict[UUID, str] = {}
    try:
        async with httpx.AsyncClient(timeout=settings.PROFILE_LOOKUP_TIMEOUT_SECONDS) as client:
            for start in range(0, len(user_ids), BATCH):
                batch = user_ids[start : start + BATCH]
                response = await client.post(url, json={"ids": [str(u) for u in batch]}, headers=headers)
                response.raise_for_status()
                fetched.update({UUID(item["id"]): str(item["name"]) for item in response.json()["items"]})
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError, TypeError, AttributeError) as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        log.warning("Names lookup failed", extra={"error": type(exc).__name__, "status": status})
        raise NamesUnavailable("auth-service didn't answer with names") from None
    return fetched
