"""The community goal (leaderboard-service ``GET /community/goal``), kept here for a short while.

The answer is the same for everyone (no token, no query), so one copy is kept for
``COMMUNITY_GOAL_TTL_SECONDS``, keyed on nothing but the route; losing it on a restart is fine.
A successful admin write through this gateway drops it (another gateway instance keeps its copy
until it expires). Only one request fetches at a time; with an expired copy the others answer
with it meanwhile rather than wait. A fetch that started before a write never stores its answer.

A new log's ``goal_contribution`` (``contribution()``) is what that log adds in the goal's metric,
from the impact activity-service returned with it: never added to the goal's progress here (the
leaderboard counts it once its event arrives). It reuses the copy, and only when there is none
makes one best-effort fetch bounded by ``GOAL_CONTRIBUTION_TIMEOUT_SECONDS``; on any failure it
is null and the log still succeeds.
"""

from __future__ import annotations

import asyncio
import math
import time
from datetime import date
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status

from app.config_utils import ConfigMapper
from app.logging_config import get_gateway_logger
from app.services.http_client import downstream_headers, upstream_error
from app.services.leaderboard import LeaderboardClient

log = get_gateway_logger(__name__)


class GoalCache:
    def __init__(self, client: LeaderboardClient) -> None:
        self._client = client
        self._body: dict[str, Any] | None = None  # the last good answer, {"goal": ... | null}
        self._loaded_at = 0.0
        self._generation = 0  # bumped by invalidate(): older fetches don't store their answer
        self._lock = asyncio.Lock()

    def _fresh(self) -> dict[str, Any] | None:
        if self._body is not None and time.monotonic() - self._loaded_at < ConfigMapper.get().COMMUNITY_GOAL_TTL_SECONDS:
            return self._body
        return None

    def invalidate(self) -> None:
        self._body = None
        self._generation += 1

    async def get(self, timeout: float | None = None) -> dict[str, Any]:
        """The leaderboard's answer; an ``HTTPException`` (the usual mapping) when it fails."""
        body = self._fresh()
        if body is not None:
            return body
        if self._lock.locked() and self._body is not None:
            return self._body  # someone is refreshing: the expired copy beats waiting
        async with self._lock:
            return self._fresh() or await self._fetch(timeout)

    async def _fetch(self, timeout: float | None) -> dict[str, Any]:
        generation = self._generation
        response = await self._client.request("GET", "/community/goal", headers=downstream_headers(None), timeout=timeout)
        if response.status_code != status.HTTP_200_OK:
            raise upstream_error(response)
        try:
            body = response.json()
        except ValueError:
            body = None
        if not isinstance(body, dict) or "goal" not in body:
            log.warning("Community goal answer has an unknown shape")
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Upstream service error")
        if generation == self._generation:
            self._body, self._loaded_at = body, time.monotonic()
        return body

    async def contribution(self, submission: dict[str, Any]) -> dict[str, Any] | None:
        """``goal_contribution`` for a new log; None without an active goal or on any failure."""
        timeout = ConfigMapper.get().GOAL_CONTRIBUTION_TIMEOUT_SECONDS
        try:
            body = await asyncio.wait_for(self.get(timeout=timeout), timeout)
        except Exception as exc:  # pylint: disable=broad-exception-caught  # best effort: the log succeeded
            log.warning("Community goal unavailable for a log", extra={"error": type(exc).__name__})
            return None
        return goal_contribution(body.get("goal"), submission)


def _log_day(submission: dict[str, Any]) -> date | None:
    """The log's UTC day, ``today.day`` (activity-service always sends it); None if unreadable."""
    today = submission.get("today")
    try:
        return date.fromisoformat(today["day"])  # type: ignore[index]
    except (KeyError, TypeError, ValueError):
        return None


def goal_contribution(goal: Any, submission: dict[str, Any]) -> dict[str, Any] | None:
    """``{goal_id, metric, amount}`` when the goal covers the log's day, else None. ``amount`` is
    the log's own impact in the goal's metric, 0 when it has none in that metric."""
    if not isinstance(goal, dict):
        return None
    try:
        goal_id, metric = str(UUID(str(goal["id"]))), str(goal["metric"])
        starts_on, ends_on = date.fromisoformat(goal["starts_on"]), date.fromisoformat(goal["ends_on"])
    except (KeyError, TypeError, ValueError):
        return None
    day = _log_day(submission)
    if day is None or not starts_on <= day <= ends_on:
        return None  # ended (still on show for a few days) or not started
    impact = submission.get("impact")
    value = impact.get(metric) if isinstance(impact, dict) else None
    valid = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0
    return {"goal_id": goal_id, "metric": metric, "amount": round(float(value), 3) if valid else 0.0}
