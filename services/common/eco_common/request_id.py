"""One id per request, so a request can be followed through every service's logs.

    app.add_middleware(RequestIdMiddleware)              # in create_app(), added last
    client.get(url, headers={**request_id_headers()})     # forward it on calls to other services

The id is the caller's ``X-Request-ID`` (the gateway, or nginx in front of it) when it passes
the same rule the gateway applies, else a new one. It is returned in the response header and
every log record written while handling the request carries it (``eco_common.logging``).
"""

from __future__ import annotations

import re
import uuid
from contextvars import ContextVar, Token

from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_ID_HEADER = "X-Request-ID"
_HEADER_KEY = REQUEST_ID_HEADER.lower().encode("latin-1")
# Accept a caller's id only if it is short and harmless in logs and headers (the gateway's rule).
_VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,128}")

_request_id: ContextVar[str | None] = ContextVar("eco_request_id", default=None)
# Starlette's ServerErrorMiddleware handles an unhandled error outside every user middleware,
# after the id was reset: the middleware tags the error with it so the 500 log and response keep it.
_ERROR_ATTR = "eco_request_id"


def is_valid_request_id(value: str) -> bool:
    return _VALID_REQUEST_ID.fullmatch(value) is not None


def new_request_id() -> str:
    return uuid.uuid4().hex


def current_request_id() -> str | None:
    """The id of the request being handled, or None outside a request."""
    return _request_id.get()


def set_request_id(value: str | None) -> Token[str | None]:
    """Set the id for the current context; pass the returned token to `reset_request_id`."""
    return _request_id.set(value)


def reset_request_id(token: Token[str | None]) -> None:
    _request_id.reset(token)


def tag_error(exc: BaseException, request_id: str) -> None:
    """Remember the request id on an error that escapes the request (see `error_request_id`)."""
    try:
        setattr(exc, _ERROR_ATTR, request_id)
    except (AttributeError, TypeError):  # an exception type that takes no attributes
        pass


def error_request_id(exc: BaseException) -> str | None:
    """The id of the request an unhandled error escaped from (None if untagged)."""
    value = getattr(exc, _ERROR_ATTR, None)
    return value if isinstance(value, str) else None


def request_id_headers() -> dict[str, str]:
    """Headers to forward the current id downstream (empty outside a request)."""
    request_id = _request_id.get()
    return {REQUEST_ID_HEADER: request_id} if request_id else {}


class RequestIdMiddleware:
    """Pure ASGI (no BaseHTTPMiddleware): sets the id for the request and echoes it back."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = ""
        for key, value in scope.get("headers") or ():
            if key.lower() == _HEADER_KEY:
                incoming = value.decode("latin-1")
                break
        request_id = incoming if is_valid_request_id(incoming) else new_request_id()
        encoded = request_id.encode("latin-1")

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", ()) if k.lower() != _HEADER_KEY]
                headers.append((_HEADER_KEY, encoded))
                message = {**message, "headers": headers}
            await send(message)

        token = _request_id.set(request_id)
        try:
            await self.app(scope, receive, send_with_id)
        except Exception as exc:
            tag_error(exc, request_id)
            raise
        finally:
            _request_id.reset(token)
