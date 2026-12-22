from __future__ import annotations

from typing import Any

import httpx
from fastapi import HTTPException, status

from app.config_utils import ConfigMapper
from app.logging_config import get_gateway_logger

log = get_gateway_logger(__name__)


def upstream_error(response: httpx.Response) -> HTTPException:
    """Map a failed downstream response to the gateway's own error.

    4xx: pass the downstream status and its ``detail`` through unchanged (previously the whole
    JSON body was re-wrapped as a string: ``{"detail": "{\\"detail\\": ...}"}``).
    5xx: a generic 502, without leaking internals.
    """

    if response.status_code >= 500:
        log.warning(
            "Upstream service error",
            extra={"upstream_url": str(response.request.url), "status": response.status_code},
        )
        return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Upstream service error")
    try:
        detail: Any = response.json().get("detail", response.json())
    except (ValueError, AttributeError):
        detail = response.text or response.reason_phrase
    return HTTPException(status_code=response.status_code, detail=detail)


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
                log.warning("Upstream service timed out", extra={"upstream_url": url})
                raise HTTPException(
                    status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                    detail="Upstream service timed out",
                ) from exc
            except httpx.HTTPError as exc:
                log.warning("Upstream service unavailable", extra={"upstream_url": url, "error": str(exc)})
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Upstream service unavailable",
                ) from exc
        return response
