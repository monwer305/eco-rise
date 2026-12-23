"""How the docs-only schemas get into openapi.json.

The gateway never parses or filters bodies: it forwards the request as it came and returns the
downstream answer byte for byte. The models in this package only describe those bodies, so a
client generated from openapi.json (TypeScript, ...) gets real types:

- responses: ``responses=responses(200, Model, "...")`` on the route decorator. FastAPI puts the
  model in the spec but never uses it at run time (no ``response_model``: nothing is validated).
- request bodies: ``openapi_extra=json_body(Model)``, a ``$ref`` to the model. ``install_openapi()``
  adds the referenced models to ``components.schemas`` (FastAPI only knows bodies it parses).

``install_openapi()`` also adds ``X-Request-ID`` to every response.
"""

from __future__ import annotations

import copy
from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from pydantic import BaseModel
from pydantic.json_schema import models_json_schema

from app.api.schemas.errors import ErrorResponse

REF_PREFIX = "#/components/schemas/"

# Request models referenced by json_body(), by component name.
_REQUEST_MODELS: dict[str, type[BaseModel]] = {}

RETRY_AFTER: dict[str, Any] = {
    "Retry-After": {
        "description": "Seconds to wait before trying again",
        "schema": {"type": "integer", "minimum": 0},
    }
}
WWW_AUTHENTICATE: dict[str, Any] = {
    "WWW-Authenticate": {"description": "`Bearer` when the token is missing", "schema": {"type": "string"}}
}
REQUEST_ID_HEADER: dict[str, Any] = {
    "description": "The request's id (the caller's `X-Request-ID` if it was a safe string, else a new one); "
    "quote it when reporting a problem",
    "schema": {"type": "string", "maxLength": 128},
}


def json_body(model: type[BaseModel], *, required: bool = True, description: str | None = None) -> dict[str, Any]:
    """``openapi_extra`` for a JSON request body described by ``model`` (documentation only)."""

    registered = _REQUEST_MODELS.setdefault(model.__name__, model)
    if registered is not model:
        raise RuntimeError(f"Two request models are named {model.__name__}")
    body: dict[str, Any] = {
        "required": required,
        "content": {"application/json": {"schema": {"$ref": f"{REF_PREFIX}{model.__name__}"}}},
    }
    if description:
        body["description"] = description
    return {"requestBody": body}


def error(description: str, *, headers: dict[str, Any] | None = None) -> dict[str, Any]:
    """One documented error status: the standard error body (``ErrorResponse``)."""

    doc: dict[str, Any] = {"model": ErrorResponse, "description": description}
    if headers:
        doc["headers"] = headers
    return doc


DEFAULT_ERROR = error(
    "Any other error, in the standard format. From the gateway itself: 502 `bad_gateway` (a service "
    "failed), 503 `service_unavailable` (unreachable), 504 `gateway_timeout`."
)


def responses(
    status: int,
    model: type[BaseModel] | None,
    description: str,
    errors: dict[int, dict[str, Any]] | None = None,
    *,
    headers: dict[str, Any] | None = None,
    also: dict[int, dict[str, Any]] | None = None,
) -> dict[int | str, dict[str, Any]]:
    """``responses=`` for a route: the success (``model`` None: no body, e.g. 204), the errors
    with a specific meaning, other successes in ``also``, and ``default`` for any other error."""

    success: dict[str, Any] = {"description": description}
    if model is not None:
        success["model"] = model
    if headers:
        success["headers"] = headers
    result: dict[int | str, dict[str, Any]] = {status: success}
    result.update(also or {})
    result.update(errors or {})
    result["default"] = DEFAULT_ERROR
    return result


def _request_schemas() -> dict[str, Any]:
    if not _REQUEST_MODELS:
        return {}
    _, top = models_json_schema(
        [(model, "validation") for model in _REQUEST_MODELS.values()],
        ref_template=REF_PREFIX + "{model}",
    )
    return dict(top.get("$defs", {}))


def build_openapi(app: FastAPI) -> dict[str, Any]:
    # A copy: FastAPI puts the dicts given to responses=/openapi_extra into the spec by
    # reference, and the changes below must not reach those shared constants.
    spec = copy.deepcopy(
        get_openapi(
            title=app.title,
            version=app.version,
            openapi_version=app.openapi_version,
            description=app.description,
            routes=app.routes,
        )
    )
    components = spec.setdefault("components", {})
    schemas: dict[str, Any] = components.setdefault("schemas", {})
    for name, schema in _request_schemas().items():
        if name in schemas and schemas[name] != schema:
            # e.g. a model used both as a request and a response whose schemas differ
            raise RuntimeError(f"Schema {name} is defined twice, differently")
        schemas[name] = schema

    for operations in spec.get("paths", {}).values():
        for operation in operations.values():
            for response in operation.get("responses", {}).values():
                response.setdefault("headers", {}).setdefault("X-Request-ID", copy.deepcopy(REQUEST_ID_HEADER))
    return spec


def install_openapi(app: FastAPI) -> None:
    """Serve (and cache) the spec with the request-body schemas and common headers added."""

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            app.openapi_schema = build_openapi(app)
        return app.openapi_schema

    app.openapi = openapi  # type: ignore[method-assign]
