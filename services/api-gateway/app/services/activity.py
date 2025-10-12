from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status

from app.config_utils import ConfigMapper
from app.services.http_client import ServiceClient


class ActivityClient(ServiceClient):
    def __init__(self) -> None:
        settings = ConfigMapper.get()
        super().__init__(settings.ACTIVITY_SERVICE_URL)

    async def list_public(self, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        response = await self.request("GET", "/activities/", params=params)
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(status_code=response.status_code, detail=response.text)
        return response.json()

    async def log_activity(self, token: str, payload: dict[str, Any]) -> dict[str, Any]:
        response = await self.request(
            "POST",
            "/activities/log",
            headers={"Authorization": f"Bearer {token}"},
            json=payload,
        )
        if response.status_code != status.HTTP_201_CREATED:
            raise HTTPException(status_code=response.status_code, detail=response.text)
        return response.json()

    async def my_stats(self, token: str) -> dict[str, Any]:
        response = await self.request(
            "GET",
            "/activities/my/stats",
            headers={"Authorization": f"Bearer {token}"},
        )
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(status_code=response.status_code, detail=response.text)
        return response.json()
