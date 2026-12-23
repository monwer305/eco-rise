"""Shared bits for pass-through routes.

JSON request bodies are described with ``app.api.schemas.json_body(Model)`` (documentation only:
the body is forwarded as it came).
"""

from __future__ import annotations

from typing import Any

# A multipart upload with one binary `file` field (profile pictures); forwarded byte for byte.
MULTIPART_FILE_BODY: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {"file": {"type": "string", "format": "binary", "description": "JPEG, PNG or WebP"}},
                }
            }
        },
    }
}
