#!/usr/bin/env python3
"""Fail on breaking changes to the event contracts (contracts/events/, ADR 0010).

Usage: event_contract_check.py BASE_DIR HEAD_DIR

Compares every `*.schema.json` of BASE_DIR with HEAD_DIR. Allowed: a new schema file, a new
optional property where unknown fields are accepted, and different ANNOTATIONS. Any other
difference in an existing schema is breaking, in either direction: producers and consumers parse
the same models. A removed event version must be listed in HEAD_DIR/retired.json.
Fails closed on anything it doesn't understand, also in a new schema, so that it is noticed when
introduced: teach this script the keyword, with a test, to allow it.
Standard library only (runs on the bare CI runner).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

ANNOTATIONS = {"title", "description", "examples", "$comment"}
VALUES = {  # compared by exact value
    "type", "format", "enum", "const", "default", "pattern", "deprecated", "uniqueItems",
    "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
    "minLength", "maxLength", "minItems", "maxItems", "minProperties", "maxProperties",
}
SCHEMAS = {"items": "[]", "additionalProperties": "{}", "propertyNames": "{key}"}  # one schema
SCHEMA_LISTS = {"anyOf", "oneOf", "allOf", "prefixItems"}
SCHEMA_MAPS = {"properties", "$defs"}  # name -> schema: the names are not keywords
KNOWN = ANNOTATIONS | VALUES | set(SCHEMAS) | SCHEMA_LISTS | SCHEMA_MAPS | {"required"}
# Other keywords beside a $ref would have to be combined with its target's: not supported.
REF_SIBLINGS = ANNOTATIONS | {"$ref", "default", "$defs"}
REF = re.compile(r"#/\$defs/([A-Za-z0-9_.-]+)")
SUFFIX = ".schema.json"


def effective(doc: dict[str, Any], node: dict[str, Any]) -> dict[str, Any]:
    """The node with its $refs followed and annotations dropped."""
    default: dict[str, Any] = {}
    seen: set[str] = set()
    while "$ref" in node:
        match = REF.fullmatch(str(node["$ref"]))
        target = doc.get("$defs", {}).get(match[1]) if match else None
        if not match or not isinstance(target, dict) or match[1] in seen:
            raise ValueError("unresolvable $ref")
        seen.add(match[1])
        if "default" in node and not default:  # the outermost one is the field's
            default = {"default": node["default"]}
        node = target
    return {k: v for k, v in {**node, **default}.items() if k not in ANNOTATIONS}


def validate(doc: dict[str, Any], node: Any, where: str = "(root)") -> None:
    """ValueError for anything in a schema this script doesn't understand."""
    if isinstance(node, bool):
        return
    if not isinstance(node, dict):
        raise ValueError(f"{where}: not a schema")
    if unknown := sorted(set(node) - (REF_SIBLINGS if "$ref" in node else KNOWN)):
        raise ValueError(f"{where}: keywords not understood here: {unknown}")
    for key, value in node.items():
        if key in SCHEMAS:
            validate(doc, value, where + SCHEMAS[key])
        elif key in SCHEMA_MAPS and isinstance(value, dict):
            for name, sub in value.items():
                validate(doc, sub, f"{where}.{name}")
        elif key in SCHEMA_LISTS and isinstance(value, list):
            for sub in value:
                validate(doc, sub, f"{where}.{key}")
        elif key in SCHEMA_MAPS | SCHEMA_LISTS or (
            key == "required" and not (isinstance(value, list) and all(isinstance(n, str) for n in value))
        ):
            raise ValueError(f"{where}: malformed {key!r}")
    try:
        effective(doc, node)
    except (ValueError, AttributeError):  # AttributeError: $defs is not an object
        raise ValueError(f"{where}: unresolvable $ref") from None


def load(path: Path) -> dict[str, Any]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise ValueError("not a JSON object")
    validate(doc, doc)
    return doc


def breaking_changes(base: dict[str, Any], head: dict[str, Any]) -> list[str]:
    """The breaking changes between two validated documents."""
    found: list[str] = []
    seen: set[tuple[int, int]] = set()  # recursive $defs: compare each pair once

    def compare(old: Any, new: Any, path: str) -> None:
        def report(what: str) -> None:
            found.append(f"{path.lstrip('.') or '(root)'}: {what}")

        if isinstance(old, bool) or isinstance(new, bool):
            if old is not new:
                report("schema changed")
            return
        if (id(old), id(new)) in seen:
            return
        seen.add((id(old), id(new)))
        old, new = effective(base, old), effective(head, new)
        before, after = old.get("properties", {}), new.get("properties", {})
        was, now = set(old.get("required", [])), set(new.get("required", []))
        removed, added = set(before) - set(after), set(after) - set(before)
        for name in sorted(removed):
            report(f"property {name!r} removed or renamed")
        for name in sorted(was - now - removed):
            report(f"{name!r} is no longer required")
        for name in sorted(now - was):
            report(f"{name!r} is now required")
        if old.get("additionalProperties", True) is not True:
            for name in sorted(added - now):  # deployed consumers would reject it
                report(f"new property {name!r} in an object closed to unknown fields")
        for name in sorted(set(before) & set(after)):
            compare(before[name], after[name], f"{path}.{name}")
        for key in sorted((set(old) | set(new)) - SCHEMA_MAPS - {"required"}):
            if key not in old or key not in new:
                report(f"{key!r} {'added' if key in new else 'removed'}")
            elif key in SCHEMAS:
                compare(old[key], new[key], path + SCHEMAS[key])
            elif key in SCHEMA_LISTS and len(old[key]) == len(new[key]):
                for i, (a, b) in enumerate(zip(old[key], new[key])):
                    compare(a, b, f"{path}<{key} {i}>")
            elif json.dumps(old[key], sort_keys=True) != json.dumps(new[key], sort_keys=True):
                report(f"{key!r} changed")  # compared as JSON: in Python 1 == True

    compare(base, head, "")
    return found


def retired_files(path: Path) -> set[str]:
    """Schema file names retired.json lets go; ValueError if it is malformed."""
    names: set[str] = set()
    entries = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    if not isinstance(entries, list):
        raise ValueError("not a list")
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict) or set(entry) != {"event", "version", "reason"}:
            raise ValueError(f"entry {i} must have exactly event, version and reason")
        if type(entry["version"]) is not int or not str(entry["reason"] or "").strip():
            raise ValueError(f"entry {i} needs a version number and a reason")
        names.add(f"{entry['event']}.v{entry['version']}{SUFFIX}")  # never the envelope: it has no version
    return names


def check(base_dir: Path, head_dir: Path) -> list[str]:
    failures: list[str] = []
    retired: set[str] = set()
    try:
        retired = retired_files(head_dir / "retired.json")
    except (OSError, ValueError) as exc:
        failures.append(f"retired.json: {exc}")
    base_names, head_names = ({p.name for p in d.glob(f"*{SUFFIX}")} for d in (base_dir, head_dir))
    gone = sorted(base_names - head_names - retired)
    failures += [f"{name}: schema removed and not listed in retired.json" for name in gone]
    failures += [f"{name}: listed in retired.json but still there" for name in sorted(head_names & retired)]
    for name in sorted(head_names):
        try:
            head = load(head_dir / name)
            if name in base_names:
                failures += [f"{name}: {b}" for b in breaking_changes(load(base_dir / name), head)]
        except (OSError, ValueError) as exc:
            failures.append(f"{name}: cannot be checked: {exc}")
    return failures


def main(argv: list[str]) -> int:
    if len(argv) != 3 or not any(Path(argv[1]).glob(f"*{SUFFIX}")):
        print("Usage: event_contract_check.py BASE_DIR HEAD_DIR (BASE_DIR must have schemas)")
        return 2
    failures = check(Path(argv[1]), Path(argv[2]))
    print(*(f"BREAKING: {failure}\n" for failure in failures), sep="", end="")
    print(f"{len(failures)} breaking change(s) or unreadable contract(s).")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
