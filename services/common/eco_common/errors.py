"""One error format for every EcoRise API.

Every error response, from any service, has this body:

    {"error": {"code": "not_found", "message": "Activity not found"}}

Validation errors (422) also list what was wrong, per field:

    {"error": {"code": "validation_error", "message": "Request is invalid",
               "fields": [{"field": "body.points", "message": "Input should be ..."}]}}

`code` is stable and meant for programs (apps switch on it); `message` is for people and may
change. Raise errors as usual (`HTTPException(404, detail="Activity not found")`): the status
picks the code. For a more specific code, use `api_error()`. Install with
`install_error_handlers(app)` in each service's `create_app()`.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from eco_common.request_id import REQUEST_ID_HEADER, error_request_id

log = logging.getLogger(__name__)

CODES: dict[int, str] = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    502: "bad_gateway",
    503: "service_unavailable",
    504: "gateway_timeout",
}

DEFAULT_MESSAGES: dict[int, str] = {
    401: "Not authenticated",
    403: "Not allowed",
    404: "Not found",
    405: "Method not allowed",
    422: "Request is invalid",
    500: "Internal server error",
}


def default_code(status_code: int) -> str:
    if status_code in CODES:
        return CODES[status_code]
    return "client_error" if status_code < 500 else "server_error"


def error_body(
    status_code: int,
    message: str | None = None,
    *,
    code: str | None = None,
    fields: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    error: dict[str, Any] = {
        "code": code or default_code(status_code),
        "message": message or DEFAULT_MESSAGES.get(status_code, "Request failed"),
    }
    if fields:
        error["fields"] = fields
    return {"error": error}


def api_error(
    status_code: int, code: str, message: str, headers: dict[str, str] | None = None
) -> HTTPException:
    """An HTTPException with a specific error code, e.g. api_error(409, "activity_logged", ...)."""
    return HTTPException(status_code=status_code, detail={"code": code, "message": message}, headers=headers)


def is_error_body(body: Any) -> bool:
    """True for a body already in this format (e.g. one a downstream service returned)."""
    return (
        isinstance(body, dict)
        and isinstance(body.get("error"), dict)
        and isinstance(body["error"].get("code"), str)
        and isinstance(body["error"].get("message"), str)
    )


def _from_detail(status_code: int, detail: Any) -> dict[str, Any]:
    if isinstance(detail, dict) and isinstance(detail.get("code"), str):
        return error_body(status_code, str(detail.get("message") or ""), code=detail["code"])
    if is_error_body(detail):
        return detail
    if isinstance(detail, str):
        return error_body(status_code, detail)
    return error_body(status_code)


def _field_name(loc: tuple[Any, ...] | list[Any]) -> str:
    return ".".join(str(part) for part in loc)


def validation_fields(errors: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [{"field": _field_name(err.get("loc", ())), "message": str(err.get("msg", ""))} for err in errors]


async def _http_exception_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    return JSONResponse(
        _from_detail(exc.status_code, exc.detail),
        status_code=exc.status_code,
        headers=getattr(exc, "headers", None),
    )


async def _validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        error_body(422, fields=validation_fields(list(exc.errors()))),
        status_code=422,
    )


async def _unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
    # Never leak internals; the traceback goes to the log. This runs outside the request-id
    # middleware (after its context was reset), so the id comes from the error itself.
    request_id = error_request_id(exc)
    log.error(
        "Unhandled error",
        exc_info=exc,
        extra={"path": request.url.path, "method": request.method, "request_id": request_id},
    )
    headers = {REQUEST_ID_HEADER: request_id} if request_id else None
    return JSONResponse(error_body(500), status_code=500, headers=headers)


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _validation_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, _unhandled_handler)
