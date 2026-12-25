"""HTTP plumbing shared by every downstream client.

Each downstream service gets one pooled ``httpx.AsyncClient``, created on first use and closed
at shutdown, instead of a new connection per request. ``forward()`` passes a request through
unchanged (method, path, query, body, auth) and returns the downstream response as is;
``upstream_error()`` maps a failed downstream response for the aggregation endpoints.

A call is retried once, whatever the method, only when the upstream almost certainly hasn't
processed it (uvicorn only closes idle connections): the connect failed, or a pooled connection
the service had just closed (keep-alive) was reused and closed before any response byte. A rare
crash mid-request on a reused connection looks the same and is retried too. Timeouts, other
errors and responses never are.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
from fastapi import HTTPException, Request, Response, status

from eco_common.errors import is_error_body

from app.config_utils import ConfigMapper
from app.logging_config import get_gateway_logger
from app.request_context import get_request_id

log = get_gateway_logger(__name__)

# Request headers worth passing downstream; everything else (cookies, hop-by-hop headers,
# the client's own X-Forwarded-For) is dropped.
_FORWARDED_REQUEST_HEADERS = ("authorization", "content-type", "accept", "accept-language", "idempotency-key")
# Downstream response headers the caller needs; the rest (server, date, content-length) are rebuilt.
_FORWARDED_RESPONSE_HEADERS = ("retry-after", "www-authenticate", "location", "idempotent-replayed", "cache-control")


# Part of httpcore's RemoteProtocolError message when the server closed the connection before
# any byte of a response ("Server disconnected without sending a response.").
_DISCONNECTED = "without sending a response"


def _retryable(exc: httpx.HTTPError, opened_connection: bool) -> bool:
    """Whether the upstream almost certainly hasn't processed the request: retry for any method.

    ConnectError: no connection, nothing sent. A disconnect before any response on a *reused*
    connection is the keep-alive race (#20): uvicorn only closes idle connections. (A rare crash
    mid-request on a reused connection looks the same.) On a connection opened for this call it
    is more likely a crash mid-request: not retried.
    """
    if isinstance(exc, httpx.ConnectError):
        return True
    return isinstance(exc, httpx.RemoteProtocolError) and _DISCONNECTED in str(exc) and not opened_connection


def upstream_error(response: httpx.Response) -> HTTPException:
    """Map a failed downstream response to the gateway's own error.

    4xx: the downstream status and error body pass through unchanged (every service uses the
    eco_common.errors format; an older ``{"detail": ...}`` body is converted to it).
    5xx: a generic 502, without leaking internals.
    """

    if response.status_code >= 500:
        log.warning(
            "Upstream service error",
            extra={"upstream_url": str(response.request.url), "status": response.status_code},
        )
        return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Upstream service error")
    try:
        body = response.json()
        detail: Any = body.get("detail", body) if isinstance(body, dict) else body
    except ValueError:
        detail = response.text or response.reason_phrase
    headers = {k: v for k, v in response.headers.items() if k.lower() in _FORWARDED_RESPONSE_HEADERS}
    return HTTPException(status_code=response.status_code, detail=detail, headers=headers or None)


def downstream_headers(request: Request | None, extra: dict[str, str] | None = None) -> dict[str, str]:
    """Headers for a downstream call: request id, the caller's address, selected client headers."""

    headers: dict[str, str] = {"X-Request-ID": get_request_id()}
    if request is not None:
        for name in _FORWARDED_REQUEST_HEADERS:
            value = request.headers.get(name)
            if value is not None:
                headers[name] = value
        # One address we resolved ourselves (uvicorn already applied any trusted proxy's
        # X-Forwarded-For), never the client-supplied header: it could be spoofed.
        if request.client is not None:
            headers["X-Forwarded-For"] = request.client.host
        headers["X-Forwarded-Proto"] = request.url.scheme
    if extra:
        headers.update(extra)
    return headers


def _is_deliberate_503(response: httpx.Response, codes: frozenset[str]) -> bool:
    """A 503 whose shared-format error code is one of ``codes``."""
    if not codes or response.status_code != status.HTTP_503_SERVICE_UNAVAILABLE:
        return False
    try:
        body = response.json()
    except ValueError:
        return False
    return is_error_body(body) and body["error"]["code"] in codes


class ServiceClient:
    def __init__(self, base_url: str | Any, name: str) -> None:
        self.name = name
        self._base_url = str(base_url).rstrip("/")
        self._client: httpx.AsyncClient | None = None

    def _http(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            settings = ConfigMapper.get()
            self._client = httpx.AsyncClient(
                base_url=self._base_url,
                timeout=settings.REQUEST_TIMEOUT_SECONDS,
                limits=httpx.Limits(
                    max_connections=settings.MAX_CONNECTIONS_PER_SERVICE,
                    max_keepalive_connections=settings.MAX_CONNECTIONS_PER_SERVICE,
                    keepalive_expiry=settings.UPSTREAM_KEEPALIVE_EXPIRY_SECONDS,
                ),
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def request(
        self,
        method: str,
        path: str,
        headers: dict[str, str] | None = None,
        json: Any | None = None,
        params: Any | None = None,
        content: bytes | None = None,
        timeout: float | None = None,
    ) -> httpx.Response:
        url = f"{self._base_url}/{path.lstrip('/')}"
        kwargs: dict[str, Any] = {"headers": headers, "json": json, "params": params, "content": content}
        if timeout is not None:
            kwargs["timeout"] = timeout
        try:
            return await self._send(method, url, kwargs)
        except httpx.TimeoutException as exc:
            log.warning("Upstream service timed out", extra={"service": self.name, "upstream_url": url})
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Upstream service timed out",
            ) from exc
        except httpx.HTTPError as exc:
            log.warning(
                "Upstream service unavailable",
                extra={"service": self.name, "upstream_url": url, "error_type": type(exc).__name__, "error": str(exc)},
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Upstream service unavailable",
            ) from exc

    async def _send(self, method: str, url: str, kwargs: dict[str, Any]) -> httpx.Response:
        """One request, plus one retry when ``_retryable()`` says the upstream hasn't processed it."""
        for attempt in (1, 2):
            opened: list[bool] = [False]

            async def trace(event: str, _info: dict[str, Any], opened: list[bool] = opened) -> None:
                # httpcore reports "connection.connect_tcp.started" (or _unix_socket) for a new one.
                if event.startswith("connection.connect_"):
                    opened[0] = True

            try:
                return await self._http().request(method, url, extensions={"trace": trace}, **kwargs)
            except httpx.TimeoutException:
                raise
            except httpx.HTTPError as exc:
                if attempt == 2 or not _retryable(exc, opened[0]):
                    raise
                log.info(
                    "Retrying upstream call once",
                    extra={"service": self.name, "upstream_url": url, "error_type": type(exc).__name__},
                )
        raise AssertionError("unreachable")  # pragma: no cover

    async def get_json(self, request: Request, path: str) -> Any:
        """GET ``path`` with the caller's headers; the JSON body, or ``upstream_error()`` unless 200."""
        response = await self.request("GET", path, headers=downstream_headers(request))
        if response.status_code != status.HTTP_200_OK:
            raise upstream_error(response)
        return response.json()

    async def forward(
        self,
        request: Request,
        path: str,
        json_body: Any | None = None,
        content: bytes | None = None,
        pass_through_503: frozenset[str] = frozenset(),
    ) -> Response:
        """Pass ``request`` to ``path`` on this service and return the response unchanged.

        ``path`` is built by the route from validated parameters, never from the raw URL, so
        callers can only reach the endpoints the gateway declares. ``json_body``, if given,
        replaces the caller's body (the web session routes send the cookie's token this way).
        ``content``, if given, is the caller's body already read (the avatar upload reads it
        itself, to refuse it early when too large); its content type passes through unchanged.
        ``pass_through_503``: error codes (e.g. ``avatars_unavailable``) for which a downstream
        503 with that code in the shared error format (a deliberate "unavailable, try later") is
        returned as is, with its Retry-After, instead of becoming 502; any other 5xx is still 502.
        """

        if content is not None:
            headers = downstream_headers(request)
        elif json_body is None:
            headers, content = downstream_headers(request), await request.body() or None
        else:
            headers = downstream_headers(request, extra={"content-type": "application/json"})
            content = json.dumps(json_body).encode()
        response = await self.request(
            request.method,
            path,
            headers=headers,
            params=request.query_params,
            content=content,
        )
        if response.status_code >= 500 and not _is_deliberate_503(response, pass_through_503):
            raise upstream_error(response)
        headers = {k: v for k, v in response.headers.items() if k.lower() in _FORWARDED_RESPONSE_HEADERS}
        return Response(
            content=response.content,
            status_code=response.status_code,
            headers=headers,
            media_type=response.headers.get("content-type"),
        )

    async def is_healthy(self, path: str, timeout: float) -> bool:
        try:
            response = await self.request("GET", path, headers=downstream_headers(None), timeout=timeout)
        except HTTPException:
            return False
        return response.status_code == status.HTTP_200_OK
