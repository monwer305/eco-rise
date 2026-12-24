"""Per-request id, shared by the middleware, the logs and downstream calls."""

from __future__ import annotations

import time

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from eco_common.request_id import (
    REQUEST_ID_HEADER,
    current_request_id,
    is_valid_request_id,
    new_request_id,
    reset_request_id,
    set_request_id,
    tag_error,
)
from app.logging_config import get_gateway_logger

__all__ = ["REQUEST_ID_HEADER", "RequestContextMiddleware", "get_request_id"]

log = get_gateway_logger("app.access")


def get_request_id() -> str:
    return current_request_id() or "-"


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Give every request an id (the caller's ``X-Request-ID`` if valid, else a new UUID),
    return it in the response, pass it downstream, and log one line per request."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get(REQUEST_ID_HEADER, "")
        # Same rule and context as the backends (eco_common.request_id), so every log has the id.
        request_id = incoming if is_valid_request_id(incoming) else new_request_id()
        token = set_request_id(request_id)
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers[REQUEST_ID_HEADER] = request_id
            return response
        except Exception as exc:
            tag_error(exc, request_id)  # so the 500 log and response keep the id
            raise
        finally:
            if request.url.path not in ("/health", "/health/ready"):
                log.info(
                    "Request handled",
                    extra={
                        "request_id": request_id,
                        "method": request.method,
                        "path": request.url.path,
                        "status": status_code,
                        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                    },
                )
            reset_request_id(token)
