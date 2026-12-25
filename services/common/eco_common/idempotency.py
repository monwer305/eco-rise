"""The Idempotency-Key header (docs/conventions.md, "Retries from clients"), read the same way everywhere.

A client sends any string of up to 255 printable characters, typically a UUID it made before the
first attempt. What a repeated key returns, and what counts as the same request, is each service's own.
"""

from __future__ import annotations

import re

from eco_common.errors import api_error

IDEMPOTENCY_HEADER = "Idempotency-Key"
REPLAYED_HEADER = "Idempotent-Replayed"  # "true" on an answer that is the first result again
_KEY_PATTERN = re.compile(r"[\x21-\x7e]{1,255}")  # printable ASCII, no spaces


def parse_idempotency_key(value: str | None) -> str | None:
    """The header's value, or None when absent; 400 when it isn't a usable key."""
    if value is None:
        return None
    if not _KEY_PATTERN.fullmatch(value):
        raise api_error(
            400,
            "invalid_idempotency_key",
            f"{IDEMPOTENCY_HEADER} must be 1-255 printable characters without spaces",
        )
    return value
