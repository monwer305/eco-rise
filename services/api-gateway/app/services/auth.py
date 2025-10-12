from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status

from app.config_utils import ConfigMapper
from app.services.http_client import ServiceClient


class AuthClient(ServiceClient):
    def __init__(self) -> None:
        settings = ConfigMapper.get()
        super().__init__(settings.AUTH_SERVICE_URL)

    async def login(self, payload: dict[str, Any]) -> dict[str, Any]:
        response = await self.request("POST", "/auth/login", json=payload)
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(status_code=response.status_code, detail=response.text)
        return response.json()

    async def register(self, payload: dict[str, Any]) -> dict[str, Any]:
        response = await self.request("POST", "/auth/register", json=payload)
        if response.status_code != status.HTTP_201_CREATED:
            raise HTTPException(status_code=response.status_code, detail=response.text)
        return response.json()

    async def verify(self, token: str) -> dict[str, Any]:
        response = await self.request(
            "GET",
            "/auth/verify",
            headers={"Authorization": f"Bearer {token}"},
        )
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(status_code=response.status_code, detail=response.text)
        return response.json()

    async def refresh(self, refresh_token: str) -> dict[str, Any]:
        response = await self.request(
            "POST",
            "/auth/refresh",
            json={"refresh_token": refresh_token},
        )
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(status_code=response.status_code, detail=response.text)
        return response.json()
