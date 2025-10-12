from __future__ import annotations

from typing import Any

import httpx
from fastapi import HTTPException, status

from app.config_utils import ConfigMapper


class ServiceClient:
    def __init__(self, base_url: str | Any) -> None:
        self._base_url = str(base_url).rstrip("/")
        settings = ConfigMapper.get()
        self._timeout = settings.REQUEST_TIMEOUT_SECONDS

    async def request(
        self,
        method: str,
        path: str,
        headers: dict[str, str] | None = None,
        json: Any | None = None,
        params: dict[str, Any] | None = None,
    ) -> httpx.Response:
        url = f"{self._base_url}/{path.lstrip('/')}"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            try:
                response = await client.request(
                    method,
                    url,
                    headers=headers,
                    json=json,
                    params=params,
                )
            except httpx.TimeoutException as exc:
                raise HTTPException(
                    status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                    detail=f"Upstream service timed out: {self._base_url}",
                ) from exc
            except httpx.HTTPError as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=f"Upstream service unavailable: {self._base_url}",
                ) from exc
        return response
