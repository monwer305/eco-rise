"""Who may be shown by name (Phase 1 privacy settings; eco_common.enums.Visibility).

auth-service owns each person's choice. Rankings ask it, per page, which of the listed people
are public: those are shown with their display name and profile picture (ADR 0009), everyone
else anonymously (no name, no picture, no id). Private by default: if auth-service is unreachable, slow or not configured, everyone on
the page is shown anonymously. Answers are cached in-process for PROFILE_CACHE_SECONDS, so a
change of mind shows within that time.
"""

from __future__ import annotations

import time
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx

from eco_common.request_id import request_id_headers
from app.config_utils import ConfigMapper
from app.logging_config import get_logger

log = get_logger(__name__)

_ANONYMOUS = object()  # cached "not public"


@dataclass(frozen=True)
class PublicProfile:
    """What a public person shows to others; either may be None (the app shows a placeholder)."""

    display_name: str | None = None
    avatar_url: str | None = None

_cache: dict[UUID, tuple[float, Any]] = {}


def clear_cache() -> None:
    _cache.clear()


async def public_profiles(user_ids: Iterable[UUID]) -> dict[UUID, PublicProfile]:
    """{user_id: PublicProfile} for the public people among ``user_ids``."""
    settings = ConfigMapper.get()
    now = time.monotonic()
    wanted = list(dict.fromkeys(user_ids))
    result: dict[UUID, PublicProfile] = {}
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
        profile = fetched.get(user_id, _ANONYMOUS)
        _cache[user_id] = (expires, profile)
        if profile is not _ANONYMOUS:
            result[user_id] = profile
    return result


async def _fetch(settings: Any, user_ids: list[UUID]) -> dict[UUID, PublicProfile]:
    async with httpx.AsyncClient(timeout=settings.PROFILE_LOOKUP_TIMEOUT_SECONDS) as client:
        response = await client.get(
            f"{settings.AUTH_SERVICE_URL.rstrip('/')}/internal/users/profiles",
            params=[("ids", str(u)) for u in user_ids],
            headers={"X-Internal-Secret": settings.INTERNAL_SECRET, **request_id_headers()},
        )
    response.raise_for_status()
    return {
        UUID(item["id"]): PublicProfile(display_name=item.get("display_name"), avatar_url=item.get("avatar_url"))
        for item in response.json()["items"]
    }


async def with_names(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Leaderboard rows with `display_name` and `avatar_url`; anonymous people get neither,
    and no `user_id`."""
    profiles = await public_profiles(UUID(str(e["user_id"])) for e in entries)
    shown = []
    for entry in entries:
        user_id = UUID(str(entry["user_id"]))
        profile = profiles.get(user_id)
        if profile is not None:
            shown.append(
                {**entry, "anonymous": False, "display_name": profile.display_name, "avatar_url": profile.avatar_url}
            )
        else:
            shown.append({**entry, "user_id": None, "anonymous": True, "display_name": None, "avatar_url": None})
    return shown
