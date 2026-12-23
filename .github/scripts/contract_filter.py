#!/usr/bin/env python3
"""Filter `oasdiff breaking --format json` output for the api-contract CI job.

Usage: contract_filter.py BASE_SPEC HEAD_SPEC OASDIFF_JSON

Exits 1 if any error-level (ERR) change remains after removing exactly these exempt cases:

  `new-required-request-property` or `request-body-additional-properties-narrowed` on an
  operation whose request body in the BASE spec was the bare placeholder `{"type": "object"}`
  (optionally with `title`/`description`; no `properties`, no `$ref` after resolving, no
  `allOf`/`anyOf`/`oneOf`) for every content type.

Such a body accepted "any object" in the contract while the downstream service always required
those fields and rejected unknown keys (422), so documenting that breaks no working client. The
exemption cannot hide a later break: once the base spec has a real schema for a body, the
condition no longer holds.

Standard library only (runs on the bare CI runner).
"""
from __future__ import annotations

import json
import re
import sys
from typing import Any

# id -> why it is harmless when the base body was the placeholder
EXEMPT_IDS = {
    "new-required-request-property": "documented an already-required field on an untyped body",
    "request-body-additional-properties-narrowed": (
        "documented that an untyped body already rejected unknown fields"
    ),
}
ERR_LEVEL = 3  # oasdiff levels: 1 INFO, 2 WARN, 3 ERR
PLACEHOLDER_KEYS = {"type", "title", "description"}


def resolve(spec: dict[str, Any], node: Any) -> Any:
    """Follow local `#/...` $refs (chained); return None for anything unresolvable."""
    seen: set[str] = set()
    while isinstance(node, dict) and "$ref" in node:
        ref = node["$ref"]
        if not isinstance(ref, str) or not ref.startswith("#/") or ref in seen:
            return None
        seen.add(ref)
        target: Any = spec
        for part in ref[2:].split("/"):
            part = part.replace("~1", "/").replace("~0", "~")
            if not isinstance(target, dict) or part not in target:
                return None
            target = target[part]
        node = target
    return node


def is_placeholder(schema: Any) -> bool:
    return (
        isinstance(schema, dict)
        and schema.get("type") == "object"
        and set(schema) <= PLACEHOLDER_KEYS
    )


def _template(path: str) -> str:
    return re.sub(r"\{[^}]*\}", "{}", path)


def find_operation(spec: dict[str, Any], path: str, method: str) -> dict[str, Any] | None:
    paths = spec.get("paths") or {}
    item = paths.get(path)
    if item is None:  # oasdiff matches paths ignoring parameter names
        matches = [v for k, v in paths.items() if _template(k) == _template(path)]
        item = matches[0] if len(matches) == 1 else None
    item = resolve(spec, item)
    if not isinstance(item, dict):
        return None
    op = item.get(method.lower())
    return op if isinstance(op, dict) else None


def base_body_was_placeholder(base: dict[str, Any], path: str, method: str) -> bool:
    op = find_operation(base, path, method)
    if op is None:
        return False
    body = resolve(base, op.get("requestBody"))
    if not isinstance(body, dict):
        return False
    content = body.get("content")
    if not isinstance(content, dict) or not content:
        return False
    for media in content.values():
        if not isinstance(media, dict) or not is_placeholder(resolve(base, media.get("schema"))):
            return False
    return True


def describe(change: dict[str, Any]) -> str:
    return (
        f"{change.get('operation', '?')} {change.get('path', '?')}: "
        f"[{change.get('id', '?')}] {change.get('text', '')}"
    )


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    with open(argv[1], encoding="utf-8") as f:
        base = json.load(f)
    with open(argv[3], encoding="utf-8") as f:
        changes = json.load(f)
    # HEAD_SPEC (argv[2]) is accepted for symmetry and future checks; the exemption only
    # depends on the base spec.
    if changes is None:
        changes = []
    if not isinstance(changes, list):
        print(f"unexpected oasdiff output (expected a JSON list): {type(changes).__name__}")
        return 2

    ignored: list[dict[str, Any]] = []
    remaining: list[dict[str, Any]] = []
    for change in changes:
        if not isinstance(change, dict) or not isinstance(change.get("level"), int):
            print(f"unexpected oasdiff entry, failing: {change!r}")
            return 2
        if change["level"] < ERR_LEVEL:
            print(f"warning (does not fail): {describe(change)}")
            continue
        if (
            change.get("id") in EXEMPT_IDS
            and isinstance(change.get("path"), str)
            and isinstance(change.get("operation"), str)
            and base_body_was_placeholder(base, change["path"], change["operation"])
        ):
            ignored.append(change)
        else:
            remaining.append(change)

    for change in ignored:
        print(f"ignored: {EXEMPT_IDS[change['id']]}: {describe(change)}")
    for change in remaining:
        print(f"BREAKING: {describe(change)}")
    print(f"{len(remaining)} breaking change(s), {len(ignored)} ignored.")
    return 1 if remaining else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
