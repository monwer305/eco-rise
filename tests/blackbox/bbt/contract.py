"""Contract check: every response must match the gateway's openapi.json.

The gateway's schemas are written by hand from the services' code (services/api-gateway/app/api/
schemas), so they can drift from what the services really return. The runner checks each
response it gets against the spec:

- its status is documented for the operation (or the operation has a ``default``);
- its JSON body validates against that status's schema, with objects closed: where a schema
  doesn't say ``additionalProperties``, undocumented fields are an error here (the spec itself
  stays open, for forward compatibility);
- for a 2xx answer to a step that sent ``json``, the request body validates against the
  documented request schema (objects open: a client may send more).

Requests whose path isn't in the spec (or another host, e.g. a picture URL) are skipped.
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import ValidationError, best_match
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

DEFAULT_SPEC = Path(__file__).resolve().parents[3] / "services" / "api-gateway" / "openapi.json"
SPEC_URI = "urn:ecorise:openapi"
MAX_ERRORS = 5


@dataclass
class Operation:
    method: str
    template: str
    pattern: re.Pattern[str]
    params: int
    spec: dict[str, Any]


def _closed(schema: Any) -> Any:
    """A copy where every object schema with ``properties`` and no ``additionalProperties``
    forbids other keys."""

    if isinstance(schema, list):
        return [_closed(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    result = {key: _closed(value) for key, value in schema.items()}
    if isinstance(schema.get("properties"), dict) and "additionalProperties" not in schema:
        result["additionalProperties"] = False
    return result


def _registry(document: dict[str, Any]) -> Registry:
    return Registry().with_resource(SPEC_URI, Resource.from_contents(document, default_specification=DRAFT202012))


class Contract:
    """openapi.json, ready to check responses (and request bodies) against."""

    def __init__(self, spec: dict[str, Any], base_url: str = "") -> None:
        self.spec = spec
        self.base_host = urlsplit(base_url).netloc
        self.base_path = urlsplit(base_url).path.rstrip("/")
        self._open = _registry(spec)
        self._strict = _registry({"components": _closed(spec.get("components", {}))})
        self._operations: list[Operation] = []
        for template, item in spec.get("paths", {}).items():
            regex = "^" + re.sub(r"\\\{[^/]+?\\\}", "[^/]+", re.escape(template)) + "$"
            for method, operation in item.items():
                if isinstance(operation, dict) and "responses" in operation:
                    self._operations.append(
                        Operation(method.upper(), template, re.compile(regex), template.count("{"), operation)
                    )
        # A fixed path (/v1/activities/my) wins over a templated one (/v1/activities/{activity_id}).
        self._operations.sort(key=lambda op: op.params)
        self.checked = 0
        self.skipped = 0

    @classmethod
    def load(cls, path: str | Path, base_url: str = "") -> Contract:
        with Path(path).open(encoding="utf-8") as fh:
            return cls(json.load(fh), base_url)

    # -- matching ----------------------------------------------------------------------

    def find(self, method: str, url: httpx.URL | str) -> Operation | None:
        parts = urlsplit(str(url))
        if self.base_host and parts.netloc and parts.netloc != self.base_host:
            return None
        path = parts.path
        if self.base_path and path.startswith(self.base_path):
            path = path[len(self.base_path):] or "/"
        for operation in self._operations:
            if operation.method == method.upper() and operation.pattern.match(path):
                return operation
        return None

    # -- checking ----------------------------------------------------------------------

    def check(self, response: httpx.Response, *, request_json: Any = None, check_request: bool = False) -> list[str]:
        """Problems with this exchange (empty if it matches the spec, or isn't in it)."""

        operation = self.find(response.request.method, response.request.url)
        if operation is None:
            self.skipped += 1
            return []
        self.checked += 1
        where = f"contract {operation.method} {operation.template}"
        status = str(response.status_code)
        responses = operation.spec["responses"]
        documented = responses.get(status) or responses.get(f"{status[0]}XX") or responses.get("default")
        if documented is None:
            return [f"{where}: status {status} is not documented (documented: {', '.join(responses)})"]

        problems: list[str] = []
        schema = documented.get("content", {}).get("application/json", {}).get("schema")
        body = _json_body(response)
        if schema is not None:
            if body is _NOT_JSON:
                problems.append(f"{where} {status}: documented as JSON, got {response.headers.get('content-type')!r}")
            else:
                problems += _errors(self._strict, _closed(schema), body, f"{where} {status} response")
        elif response.content and body is not _NOT_JSON:
            problems.append(f"{where} {status}: has a JSON body, but none is documented")

        if check_request and response.is_success:
            request_schema = (
                operation.spec.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")
            )
            if request_schema is not None:
                problems += _errors(self._open, request_schema, request_json, f"{where} request")
        return problems


_NOT_JSON = object()


def _json_body(response: httpx.Response) -> Any:
    if "json" not in response.headers.get("content-type", ""):
        return _NOT_JSON
    try:
        return response.json()
    except ValueError:
        return _NOT_JSON


def _explain(error: ValidationError) -> ValidationError:
    """For "not valid under any of the given schemas" (a nullable field), the closest reason."""
    if not error.context:
        return error
    # The branch that fits the value's type (e.g. the object, not the `null` of a nullable field).
    fitting = [e for e in error.context if e.validator != "type"] or error.context
    return _explain(best_match(fitting))


JSON_TYPES = {dict: "object", list: "array", str: "string", bool: "boolean", int: "integer", float: "number"}


def _type_name(value: Any) -> str:
    return "null" if value is None else JSON_TYPES.get(type(value), type(value).__name__)


def _reason(error: ValidationError) -> str:
    """What's wrong, without the value itself: responses and requests carry tokens and
    passwords, and these messages reach the console, CI logs and JUnit reports. Field names
    and the rule (from the spec) are fine; the checked value never appears, only its type."""

    instance, rule = error.instance, error.validator
    if rule == "additionalProperties" and isinstance(instance, dict):
        known = set(error.schema.get("properties", {}))
        return f"undocumented field(s) {sorted(str(k) for k in instance if k not in known)}"
    if rule == "required" and isinstance(instance, dict):
        return f"missing required field(s) {[k for k in error.validator_value if k not in instance]}"
    if rule == "type":
        return f"expected type {error.validator_value}, got {_type_name(instance)}"
    if rule in ("enum", "const"):
        return f"fails `{rule}` (a {_type_name(instance)} not allowed here)"
    return f"fails `{rule}`: {error.validator_value!r} (got a {_type_name(instance)})"


def _errors(registry: Registry, schema: dict[str, Any], instance: Any, where: str) -> list[str]:
    schema = copy.deepcopy(schema)
    if "$ref" in schema and schema["$ref"].startswith("#/"):
        schema["$ref"] = SPEC_URI + schema["$ref"]
    else:
        schema = json.loads(json.dumps(schema).replace('"#/components/', f'"{SPEC_URI}#/components/'))
    validator = Draft202012Validator(schema, registry=registry, format_checker=FormatChecker())
    errors = sorted((_explain(e) for e in validator.iter_errors(instance)), key=lambda e: list(map(str, e.absolute_path)))
    problems = [f"{where}: at {'.'.join(map(str, e.absolute_path)) or '$'}: {_reason(e)}" for e in errors[:MAX_ERRORS]]
    if len(errors) > MAX_ERRORS:
        problems.append(f"{where}: ... and {len(errors) - MAX_ERRORS} more")
    return problems
