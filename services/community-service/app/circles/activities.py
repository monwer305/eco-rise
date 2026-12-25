"""The activity a challenge is about, asked from activity-service once, when it is created (ADR 0013)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx
from pydantic import ValidationError

from eco_common.nouns import ActivityNoun
from eco_common.request_id import request_id_headers
from app.config_utils import ConfigMapper
from app.logging_config import get_logger

log = get_logger(__name__)

TIMEOUT_SECONDS = 2.0  # the owner is waiting


class ActivitiesUnavailable(Exception):
    """activity-service didn't answer, or answered something else."""


@dataclass(frozen=True)
class ListedActivity:
    title: str
    noun: ActivityNoun | None  # what its logs are called when counted


def _noun(value: Any) -> ActivityNoun | None:
    """None for anything but two valid words: a challenge can do without."""
    try:
        return None if value is None else ActivityNoun.model_validate(value)
    except ValidationError:
        log.warning("Activity noun ignored: not two valid words")
        return None


async def find(activity_id: UUID) -> ListedActivity | None:
    """What a challenge copies of it; None when there's no such activity, or it is retired: the catalogue answers 404 to both."""
    settings = ConfigMapper.get()
    if not settings.ACTIVITY_SERVICE_URL:
        raise ActivitiesUnavailable("ACTIVITY_SERVICE_URL is not set")
    url = f"{settings.ACTIVITY_SERVICE_URL.rstrip('/')}/activities/{activity_id}"
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            response = await client.get(url, headers=request_id_headers())
        if response.status_code == httpx.codes.NOT_FOUND:
            return None
        response.raise_for_status()
        activity = response.json()
        if not activity["is_active"]:
            return None
        return ListedActivity(title=str(activity["title"]), noun=_noun(activity.get("noun")))
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError, TypeError) as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        log.warning("Activity lookup failed", extra={"error": type(exc).__name__, "status": status})
        raise ActivitiesUnavailable("activity-service didn't answer with an activity") from None
