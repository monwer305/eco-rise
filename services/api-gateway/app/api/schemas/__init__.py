"""Docs-only schemas of the gateway's public API (openapi.json), one module per area.

The models mirror the services' own schemas (the gateway may not import their code) and are
never used to parse or filter a body: see ``_openapi.py``. The black-box suites check every
response against them (tests/blackbox, contract check), so a drift shows up there.
"""

from __future__ import annotations

from typing import Any

from app.api.schemas._openapi import (
    RETRY_AFTER,
    WWW_AUTHENTICATE,
    error,
    install_openapi,
    json_body,
    responses,
)

ErrorDocs = dict[int, dict[str, Any]]

UNAUTHORIZED: ErrorDocs = {
    401: error(
        "No valid access token (`unauthorized`; the same answer whatever the reason)", headers=WWW_AUTHENTICATE
    )
}
FORBIDDEN: ErrorDocs = {403: error("The caller's role may not do this (`forbidden`)")}
VALIDATION: ErrorDocs = {422: error("The request is invalid (`validation_error`, with `fields`)")}
RATE_LIMITED: ErrorDocs = {429: error("Too many requests (`rate_limited`); try again later", headers=RETRY_AFTER)}

__all__ = [
    "FORBIDDEN",
    "RATE_LIMITED",
    "RETRY_AFTER",
    "UNAUTHORIZED",
    "VALIDATION",
    "error",
    "install_openapi",
    "json_body",
    "responses",
]
