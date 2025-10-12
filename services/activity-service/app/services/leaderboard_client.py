"""Client for integrating with the Leaderboard Service."""

from __future__ import annotations

from typing import Any, Dict

import httpx
from fastapi import HTTPException, status

from app.config_utils import ConfigMapper


class LeaderboardServiceClient:
    """Posts score updates to the leaderboard service."""

    def __init__(self) -> None:
        settings = ConfigMapper.get()
        self._base_url = settings.LEADERBOARD_SERVICE_URL.rstrip("/")
        self._timeout = settings.REQUEST_TIMEOUT_SECONDS

    async def award_points(self, user_id: str, points: int, source: str = "activity_service") -> None:
        payload: Dict[str, Any] = {
            "user_id": user_id,
            "points": points,
            "source": source,
        }

        url = f"{self._base_url}/leaderboard/update"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            try:
                response = await client.post(url, json=payload)
            except httpx.HTTPError as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Leaderboard service unavailable",
                ) from exc

        if response.status_code not in (status.HTTP_200_OK, status.HTTP_202_ACCEPTED):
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
