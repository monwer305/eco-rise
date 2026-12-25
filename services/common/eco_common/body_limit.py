"""One limit on the size of request bodies, so nobody can fill a service's memory.

    app.add_middleware(BodyLimitMiddleware, max_bytes=settings.MAX_BODY_BYTES)

In create_app(), before install_metrics() and the other add_middleware() calls: that makes it
the innermost one, so the 413 is counted and gets the request id and CORS headers.

A declared Content-Length over the limit is refused before anything is read; every other body is
counted as it arrives (never buffered here), so chunked requests are cut off too. The answer is
413 ``body_too_large`` in the shared error format.

``route_limits`` is for a route that takes larger bodies and enforces its own limit (with its own
error): {("PUT", "/users/me/avatar"): bytes}, exact method and path. There only the bytes received
are counted, as a backstop: set it above the route's own limit so the route answers first.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping

from starlette.responses import JSONResponse
from starlette.routing import Match
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from eco_common.errors import api_error, error_body

log = logging.getLogger(__name__)

CODE = "body_too_large"
MESSAGE = "The request body is too large"


def _declared_length(scope: Scope) -> bytes | None:
    """The Content-Length's digits, or None if absent or malformed (then only counting applies)."""
    for key, value in scope.get("headers") or ():
        if key.lower() == b"content-length" and value.isdigit():  # bytes: ASCII digits only
            return value.lstrip(b"0") or b"0"
    return None


def _is_over(digits: bytes, limit: int) -> bool:
    # Compare lengths first: int() raises ValueError on thousands of digits.
    return len(digits) > len(str(limit)) or int(digits) > limit


def _route_template(scope: Scope) -> str:
    """/activities/{id}, never the raw path (ids). Not routed yet when refused by its length."""
    for route in getattr(scope.get("app"), "routes", ()):
        if route.matches(scope)[0] is Match.FULL:
            return getattr(route, "path", "unmatched")
    return "unmatched"


class BodyLimitMiddleware:
    """Pure ASGI (no BaseHTTPMiddleware): see the module docstring."""

    def __init__(
        self, app: ASGIApp, max_bytes: int, route_limits: Mapping[tuple[str, str], int] | None = None
    ) -> None:
        self.app = app
        self.max_bytes = max_bytes
        self.route_limits = dict(route_limits or {})

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        route_limit = self.route_limits.get((scope["method"], scope["path"]))
        limit = self.max_bytes if route_limit is None else route_limit
        received = 0
        refused = started = False
        # An HTTPException: FastAPI passes it on while parsing a body (any other error would
        # become a 400), and error tracking doesn't report a 4xx.
        cut_off = api_error(413, CODE, MESSAGE)

        def log_refusal(**size: int) -> None:
            extra = {"method": scope["method"], "route": _route_template(scope), "limit_bytes": limit, **size}
            log.warning("Request body too large", extra=extra)

        async def refuse() -> None:
            response = JSONResponse(error_body(413, MESSAGE, code=CODE), status_code=413)
            await response(scope, receive, send)

        declared = _declared_length(scope) if route_limit is None else None
        if declared is not None and _is_over(declared, limit):
            log_refusal(declared_bytes=int(declared[:19]))
            await refuse()
            return

        async def limited_receive() -> Message:
            nonlocal received, refused
            if not refused:
                message = await receive()
                received += len(message.get("body") or b"")
                if received <= limit:
                    return message
                refused = True
                log_refusal(received_bytes=received)
            raise cut_off

        async def guarded_send(message: Message) -> None:
            nonlocal started
            if refused and not started:
                return  # whatever the app made of the cut-off, the caller gets the 413 below
            started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, guarded_send)
        except Exception as exc:  # pylint: disable=broad-except
            if not refused:
                raise
            # The cut-off itself is already logged, also as Starlette's RuntimeError from it once a
            # response had started. Anything else is a fault the caller's 413 would hide; only its
            # type, as a message can quote the body.
            late = started and type(exc) is RuntimeError and exc.__cause__ is cut_off
            if exc is not cut_off and not late:
                extra = {"error_type": type(exc).__name__, "route": _route_template(scope)}
                log.error("Error after a request body was cut off", extra=extra)
        if refused and not started:
            await refuse()
