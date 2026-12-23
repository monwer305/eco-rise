"""The subset of JSON Schema an activity's ``metadata_schema`` may use (a log's ``attributes``).

Checked when an admin creates or updates an activity (422 naming the place, never the value),
so logging never meets a schema it can't apply. Supported: ``type`` (one of SUPPORTED_TYPES, a
single string), ``properties`` (an object of schemas), ``required`` (a list of names),
``minimum``/``maximum`` (numbers), ``enum`` (a list). Other keys (``title``, ``description``,
``unit``...) are allowed and ignored by the validator.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status

SUPPORTED_TYPES = ("string", "number", "integer", "object", "boolean")
MAX_DEPTH = 5


def _refuse(path: str, rule: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail=f"metadata_schema{path}: {rule}",
    )


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_metadata_schema(schema: Any, path: str = "", depth: int = 0) -> None:
    """Raise 422 if ``schema`` uses anything the log-time validator can't apply."""
    if schema is None and depth == 0:
        return
    if not isinstance(schema, dict):
        raise _refuse(path, "must be a JSON object")
    if depth > MAX_DEPTH:
        raise _refuse(path, f"nested more than {MAX_DEPTH} levels")
    schema_type = schema.get("type")
    if schema_type is not None and (not isinstance(schema_type, str) or schema_type not in SUPPORTED_TYPES):
        raise _refuse(f"{path}.type", f"must be one of {', '.join(SUPPORTED_TYPES)} (a single string)")
    for bound in ("minimum", "maximum"):
        if bound in schema and not _is_number(schema[bound]):
            raise _refuse(f"{path}.{bound}", "must be a number")
    if "enum" in schema and not isinstance(schema["enum"], list):
        raise _refuse(f"{path}.enum", "must be a list")
    required = schema.get("required")
    if required is not None and (not isinstance(required, list) or not all(isinstance(k, str) for k in required)):
        raise _refuse(f"{path}.required", "must be a list of property names")
    properties = schema.get("properties")
    if properties is not None:
        if not isinstance(properties, dict):
            raise _refuse(f"{path}.properties", "must be an object of schemas")
        for name, subschema in properties.items():
            validate_metadata_schema(subschema, f"{path}.properties.{name}", depth + 1)
