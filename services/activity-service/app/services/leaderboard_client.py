"""Client for integrating with the Leaderboard Service (HTTP fallback when RabbitMQ is off)."""

from __future__ import annotations

from typing import Any, Dict

import httpx
from fastapi import HTTPException, status

from eco_common.request_id import request_id_headers
from app.config_utils import ConfigMapper

INTERNAL_UPDATE_PATH = "/internal/leaderboard/update"


class LeaderboardServiceClient:
    """Posts score updates to the leaderboard service's internal endpoint."""

    def __init__(self) -> None:
        settings = ConfigMapper.get()
        self._base_url = settings.LEADERBOARD_SERVICE_URL.rstrip("/")
        self._timeout = settings.REQUEST_TIMEOUT_SECONDS
        self._internal_secret = settings.INTERNAL_SECRET

    async def award_points(
        self,
        *,
        event_id: str,
        user_id: str,
        points: int,
        occurred_at: str,
        activity_id: str | None = None,
        impact: dict[str, float] | None = None,
        source: str = "activity_service",
    ) -> None:
        """Award points once per event_id; the leaderboard ignores repeats of the same id."""

        payload: Dict[str, Any] = {
            "event_id": event_id,
            "user_id": user_id,
            "points": points,
            "occurred_at": occurred_at,
            "activity_id": activity_id,
            "impact": impact or {},
            "source": source,
        }
        headers = {
            "X-Internal-Secret": self._internal_secret or "",
            **request_id_headers(),
        }

        url = f"{self._base_url}{INTERNAL_UPDATE_PATH}"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            try:
                response = await client.post(url, json=payload, headers=headers)
            except httpx.HTTPError as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Leaderboard service unavailable",
                ) from exc

        # 201: points applied. 200: this event_id was already applied (duplicate delivery).
        if response.status_code not in (status.HTTP_200_OK, status.HTTP_201_CREATED):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to update leaderboard",
            )


_leaderboard_client: LeaderboardServiceClient | None = None


def get_leaderboard_client() -> LeaderboardServiceClient:
    global _leaderboard_client
    if _leaderboard_client is None:
        _leaderboard_client = LeaderboardServiceClient()
    return _leaderboard_client
