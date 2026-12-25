"""Tests for event_contract_check.py: python3 -m unittest discover -s .github/scripts -p 'test_*.py'"""
from __future__ import annotations

import contextlib
import copy
import io
import json
import sys
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import event_contract_check as ecc  # noqa: E402

V1, ENVELOPE = "thing.done.v1.schema.json", "envelope.schema.json"
DATA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "id": {"type": "string", "format": "uuid", "description": "x"},
        "points": {"type": "integer", "minimum": 0, "default": 0},
        "title": {"type": "string", "maxLength": 10},
        "description": {"type": "string"},
        "kind": {"enum": ["a", "b"]},
        "impact": {"type": "object", "additionalProperties": {"type": "number", "minimum": 0}},
        "tags": {"type": "array", "items": {"type": "string"}},
        "closed": {"additionalProperties": False},
        "tree": {"$ref": "#/$defs/Data"},
    },
    "required": ["id", "title"],
}
SCHEMA: dict[str, Any] = {
    "$defs": {"Data": DATA},
    "type": "object",
    "properties": {
        "version": {"const": 1},
        "note": {"anyOf": [{"type": "string"}, {"type": "null"}], "default": None},
        "data": {"$ref": "#/$defs/Data"},
    },
    "required": ["version", "data"],
}
Edit = Callable[[dict[str, Any], dict[str, Any], list[str]], Any]


def run(base: dict[str, Any], head: dict[str, Any]) -> tuple[int, str]:
    """Files are name -> document, or raw text. Returns (exit code, output)."""
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as out:
        for side, files in (("base", base), ("head", head)):
            (Path(tmp) / side).mkdir()
            for name, doc in files.items():
                (Path(tmp) / side / name).write_text(doc if isinstance(doc, str) else json.dumps(doc))
        return ecc.main(["x", f"{tmp}/base", f"{tmp}/head"]), out.getvalue()


def change(edit: Edit) -> tuple[int, str]:
    """`edit` gets a copy of SCHEMA, and the nested Data's properties and required list."""
    head = copy.deepcopy(SCHEMA)
    data = head["$defs"]["Data"]
    edit(head, data["properties"], data["required"])
    return run({V1: SCHEMA}, {V1: head})


class SchemaChanges(unittest.TestCase):
    def test_allowed(self) -> None:
        cases: dict[str, Edit] = {
            "nothing": lambda d, p, r: None,
            "optional property": lambda d, p, r: d["properties"].update(extra={"type": "string"}),
            "nested, named examples": lambda d, p, r: p.update(examples={"type": "string"}),
            "annotations": lambda d, p, r: p["id"].update(
                {"title": "T", "description": "new", "examples": ["e"], "$comment": "c"}),
            "annotation next to a $ref": lambda d, p, r: d["properties"]["data"].update(title="d"),
            "required reordered": lambda d, p, r: r.reverse(),
        }
        for name, edit in cases.items():
            with self.subTest(name):
                self.assertEqual(change(edit), (0, "0 breaking change(s) or unreadable contract(s).\n"))
        # A new version and a new event.
        head = {V1: SCHEMA, "thing.done.v2.schema.json": {"type": "object"}, "a.b.v1.schema.json": SCHEMA}
        self.assertEqual(run({V1: SCHEMA}, head)[0], 0)

    def test_breaking(self) -> None:
        cases: list[tuple[str, Edit]] = [
            ("data: property 'kind' removed", lambda d, p, r: p.pop("kind")),
            ("data: property 'title' removed", lambda d, p, r: (p.pop("title"), r.remove("title"))),
            ("data.description: 'type' changed", lambda d, p, r: p["description"].update(type="integer")),
            ("data.id: 'format' removed", lambda d, p, r: p["id"].pop("format")),
            ("data.kind: 'enum' changed", lambda d, p, r: p["kind"]["enum"].append("c")),
            ("version: 'const' changed", lambda d, p, r: d["properties"]["version"].update(const=True)),
            ("data.title: 'maxLength' changed", lambda d, p, r: p["title"].update(maxLength=11)),
            ("data.title: 'maxLength' changed", lambda d, p, r: p["title"].update(maxLength=9)),
            ("data.points: 'default' changed", lambda d, p, r: p["points"].update(default=1)),
            ("impact{}: 'minimum'", lambda d, p, r: p["impact"]["additionalProperties"].update(minimum=1)),
            ("impact{}: schema changed", lambda d, p, r: p["impact"].update(additionalProperties=True)),
            ("(root): 'additionalProperties' added", lambda d, p, r: d.update(additionalProperties=False)),
            ("data.tags[]: 'type' changed", lambda d, p, r: p["tags"]["items"].update(type="integer")),
            ("note: 'anyOf' changed", lambda d, p, r: d["properties"]["note"]["anyOf"].pop()),
            ("note<anyOf 0>: 'type'", lambda d, p, r: d["properties"]["note"]["anyOf"][0].update(type="null")),
            ("data: 'kind' is now required", lambda d, p, r: r.append("kind")),
            ("'data' is no longer required", lambda d, p, r: d["required"].remove("data")),
            ("data: 'n' is now required", lambda d, p, r: (p.update(n={}), r.append("n"))),
            ("closed: new property 'n'", lambda d, p, r: p["closed"].update(properties={"n": {}})),
        ]
        for expected, edit in cases:
            with self.subTest(expected):
                code, out = change(edit)
                self.assertTrue(code == 1 and expected in out, out)
        # The envelope is compared like the events.
        self.assertEqual(run({ENVELOPE: SCHEMA}, {ENVELOPE: {"type": "object"}})[0], 1)


class Retired(unittest.TestCase):
    ENTRY = {"event": "thing.done", "version": 1, "reason": "every consumer reads v2"}

    def retire(self, retired: Any, gone: str = V1) -> tuple[int, str]:
        base = {V1: SCHEMA, ENVELOPE: SCHEMA}
        return run(base, {**{n: d for n, d in base.items() if n != gone}, "retired.json": retired})

    def test_removed_version_needs_an_entry(self) -> None:
        self.assertEqual(self.retire([self.ENTRY])[0], 0)
        self.assertEqual(run({V1: SCHEMA}, {})[0], 1)  # no retired.json
        for retired in ([], [{**self.ENTRY, "version": 2}], [{**self.ENTRY, "event": "other"}]):
            self.assertIn(f"{V1}: schema removed", self.retire(retired)[1])

    def test_malformed_entries_fail(self) -> None:
        no_reason = {"event": "thing.done", "version": 1}
        for retired in ([no_reason], [{**no_reason, "reason": " "}], [{**self.ENTRY, "version": True}],
                        [{**self.ENTRY, "x": 1}], ["thing.done"], {}, "not json"):
            self.assertIn("BREAKING: retired.json", self.retire(retired, gone="")[1], retired)

    def test_envelope_cannot_be_retired_nor_a_retired_version_stay(self) -> None:
        self.assertEqual(self.retire([{**self.ENTRY, "event": "envelope"}], gone=ENVELOPE)[0], 1)
        self.assertIn("still there", self.retire([self.ENTRY], gone="")[1])


class FailClosed(unittest.TestCase):
    def test_not_understood(self) -> None:
        bad: dict[str, Any] = {
            "bad JSON": "{", "not an object": [], "unknown keyword": {"if": {}},
            "missing $ref": {"properties": {"a": {"$ref": "#/$defs/No"}}},
            "remote $ref": {"properties": {"a": {"$ref": "other.json"}}},
            "circular $ref": {"$defs": {"A": {"$ref": "#/$defs/A"}}},
            "keyword next to a $ref": {"$defs": {"A": {}}, "$ref": "#/$defs/A", "type": "object"},
            "malformed required": {"required": "id"}, "malformed anyOf": {"anyOf": {}}, "malformed $defs": {"items": {"$ref": "#/$defs/A"}, "$defs": []},
        }
        for name, doc in bad.items():
            for base, head in (({V1: doc}, {V1: doc}), ({V1: doc}, {V1: SCHEMA}), ({ENVELOPE: SCHEMA}, {V1: doc})):
                with self.subTest(name, base=base):
                    self.assertIn(f"{V1}: cannot be checked", run(base, head)[1])

        # No base schemas at all: a failed extraction.
        self.assertEqual(run({}, {V1: SCHEMA})[0], 2)


if __name__ == "__main__":
    unittest.main()
