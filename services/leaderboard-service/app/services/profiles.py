"""Who may be shown by name (Phase 1 privacy settings; eco_common.enums.Visibility).

auth-service owns each person's choice. Rankings ask it, per page, which of the listed people
are public: those are shown with their display name, everyone else anonymously (no name, no
id). Private by default: if auth-service is unreachable, slow or not configured, everyone on
the page is shown anonymously. Answers are cached in-process for PROFILE_CACHE_SECONDS, so a
change of mind shows within that time.
"""

from __future__ import annotations

import time
from collections.abc import Iterable
from typing import Any
from uuid import UUID

import httpx

from app.config_utils import ConfigMapper
from app.logging_config import get_logger

log = get_logger(__name__)

_ANONYMOUS = object()  # cached "not public"
_cache: dict[UUID, tuple[float, Any]] = {}


def clear_cache() -> None:
    _cache.clear()


async def public_names(user_ids: Iterable[UUID]) -> dict[UUID, str | None]:
    """{user_id: display_name} for the public people among ``user_ids`` (name may be None)."""
    settings = ConfigMapper.get()
    now = time.monotonic()
    wanted = list(dict.fromkeys(user_ids))
    result: dict[UUID, str | None] = {}
    missing: list[UUID] = []
    for user_id in wanted:
        hit = _cache.get(user_id)
        if hit is not None and hit[0] > now:
            if hit[1] is not _ANONYMOUS:
                result[user_id] = hit[1]
        else:
            missing.append(user_id)
    if not missing or not settings.AUTH_SERVICE_URL:
        return result

    try:
        fetched = await _fetch(settings, missing)
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        log.warning("Profile lookup failed; showing people anonymously", extra={"error": str(exc)})
        return result  # not cached, so the next request tries again

    expires = now + settings.PROFILE_CACHE_SECONDS
    for user_id in missing:
        name = fetched.get(user_id, _ANONYMOUS)
        _cache[user_id] = (expires, name)
        if name is not _ANONYMOUS:
            result[user_id] = name
    return result


async def _fetch(settings: Any, user_ids: list[UUID]) -> dict[UUID, str | None]:
    async with httpx.AsyncClient(timeout=settings.PROFILE_LOOKUP_TIMEOUT_SECONDS) as client:
        response = await client.get(
            f"{settings.AUTH_SERVICE_URL.rstrip('/')}/internal/users/profiles",
            params=[("ids", str(u)) for u in user_ids],
            headers={"X-Internal-Secret": settings.INTERNAL_SECRET},
        )
    response.raise_for_status()
    return {UUID(item["id"]): item.get("display_name") for item in response.json()["items"]}


async def with_names(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Leaderboard rows with `display_name`; anonymous people get no name and no `user_id`."""
    names = await public_names(UUID(str(e["user_id"])) for e in entries)
    shown = []
    for entry in entries:
        user_id = UUID(str(entry["user_id"]))
        if user_id in names:
            shown.append({**entry, "anonymous": False, "display_name": names[user_id]})
        else:
            shown.append({**entry, "user_id": None, "anonymous": True, "display_name": None})
    return shown
