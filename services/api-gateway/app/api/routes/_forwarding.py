"""Shared bits for pass-through routes."""

from __future__ import annotations

from typing import Any

# Lets Swagger UI send a JSON body on routes that forward the raw request instead of parsing it.
JSON_BODY: dict[str, Any] = {
    "requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object"}}}}
}
