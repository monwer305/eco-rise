"""Query parameters the services read, documented on the gateway routes that forward them.

Documentation only (``openapi_extra``): the gateway passes the query string through and the
service validates it (a bad value is the service's 422). Same names, types and limits as there.
"""

from __future__ import annotations

from typing import Any

from eco_common.pagination import DEFAULT_LIMIT, MAX_LIMIT, MAX_OFFSET

from app.api.schemas.common import Period, UserRole


def _query(name: str, schema: dict[str, Any], description: str) -> dict[str, Any]:
    return {"name": name, "in": "query", "required": False, "schema": schema, "description": description}


LIMIT = _query("limit", {"type": "integer", "minimum": 1, "maximum": MAX_LIMIT, "default": DEFAULT_LIMIT}, "Items per page")
# No schema `maximum`: setting one on /v1 counts as a breaking change (oasdiff
# request-parameter-max-set). The services refuse more with a 422 (eco_common.pagination).
OFFSET = _query(
    "offset",
    {"type": "integer", "minimum": 0, "default": 0},
    f"Items to skip (at most {MAX_OFFSET:,}; more is a 422)",
)
PAGE = [LIMIT, OFFSET]
PERIOD = _query(
    "period",
    {"type": "string", "enum": [p.value for p in Period], "default": Period.TODAY.value},
    "today, week (since Monday), month, or all (UTC days)",
)
EMAIL_FILTER = _query("email", {"type": "string"}, "Only users whose email contains this")
ROLE_FILTER = _query("role", {"type": "string", "enum": [r.value for r in UserRole]}, "Only users with this role")
USER_FILTER = _query("user_id", {"type": "string", "format": "uuid"}, "Only this person's submissions")
ACTIVITY_FILTER = _query("activity_id", {"type": "string", "format": "uuid"}, "Only this activity's submissions")
IS_ACTIVE = _query(
    "is_active",
    {"type": "boolean"},
    "Required (a 422 without it): `true` activates, `false` deactivates. Marked optional "
    "here only because adding a required parameter to /v1 counts as a breaking change",
)
CHEERS_DAYS = _query(
    "days",
    {"type": "integer", "minimum": 1, "maximum": 365, "default": 30},
    "UTC days back, today included",
)


def idempotency_key(description: str) -> dict[str, Any]:
    """The optional `Idempotency-Key` header of a route that apps may retry."""
    return {
        "name": "Idempotency-Key",
        "in": "header",
        "required": False,
        "schema": {"type": "string", "maxLength": 255},
        "description": description,
    }


def replayed(description: str) -> dict[str, Any]:
    """The response header that comes with the first result of a repeated key."""
    return {"Idempotent-Replayed": {"description": description, "schema": {"type": "string", "enum": ["true"]}}}
