"""Tests for contract_filter.py (stdlib unittest, run by the api-contract CI job).

python3 -m unittest discover -s .github/scripts -p 'test_*.py'

The oasdiff entries use the field shapes of the pinned image's `breaking --format json`.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import contract_filter  # noqa: E402

PLACEHOLDER = {"type": "object", "title": "Body"}
REAL = {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}


def spec(body_content: dict[str, Any] | None = None, *, path: str = "/v1/things",
         method: str = "post", components: dict[str, Any] | None = None) -> dict[str, Any]:
    op: dict[str, Any] = {"operationId": "op", "responses": {"200": {"description": "ok"}}}
    if body_content is not None:
        op["requestBody"] = {"required": True, "content": body_content}
    return {
        "openapi": "3.1.0",
        "info": {"title": "t", "version": "1"},
        "paths": {path: {method: op}},
        "components": {"schemas": components or {}},
    }


def json_body(schema: dict[str, Any]) -> dict[str, Any]:
    return {"application/json": {"schema": schema}}


def entry(change_id: str, *, path: str = "/v1/things", operation: str = "POST",
          level: int = 3) -> dict[str, Any]:
    return {
        "id": change_id,
        "text": f"{change_id} text",
        "level": level,
        "operation": operation,
        "operationId": "op",
        "path": path,
        "section": "paths",
        "fingerprint": "0123456789ab",
    }


NEW_REQUIRED = "new-required-request-property"
NARROWED = "request-body-additional-properties-narrowed"


class ContractFilterTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _write(self, name: str, content: Any, raw: bool = False) -> str:
        path = os.path.join(self.tmp.name, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content if raw else json.dumps(content))
        return path

    def run_filter(self, base: Any, changes: Any, raw_changes: bool = False) -> tuple[int, str]:
        base_p = self._write("base.json", base)
        head_p = self._write("head.json", {})
        changes_p = self._write("oasdiff.json", changes, raw=raw_changes)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = contract_filter.main(["contract_filter.py", base_p, head_p, changes_p])
        return code, out.getvalue()

    # exempt cases
    def test_placeholder_base_each_exempt_id_passes(self) -> None:
        for change_id in (NEW_REQUIRED, NARROWED):
            with self.subTest(change_id=change_id):
                code, out = self.run_filter(spec(json_body(PLACEHOLDER)), [entry(change_id)])
                self.assertEqual(code, 0, out)
                self.assertIn("ignored:", out)
                self.assertIn("0 breaking change(s), 1 ignored.", out)

    def test_ref_to_placeholder_passes(self) -> None:
        base = spec(json_body({"$ref": "#/components/schemas/P"}),
                    components={"P": {"type": "object", "description": "any"}})
        code, out = self.run_filter(base, [entry(NEW_REQUIRED)])
        self.assertEqual(code, 0, out)

    def test_path_param_rename_is_matched(self) -> None:
        base = spec(json_body(PLACEHOLDER), path="/v1/users/{id}/roles", method="patch")
        change = entry(NEW_REQUIRED, path="/v1/users/{user_id}/roles", operation="PATCH")
        code, out = self.run_filter(base, [change])
        self.assertEqual(code, 0, out)

    def test_warn_only_passes(self) -> None:
        code, out = self.run_filter(spec(json_body(REAL)),
                                    [entry("request-property-removed", level=2)])
        self.assertEqual(code, 0, out)
        self.assertIn("warning (does not fail)", out)

    def test_no_changes_passes(self) -> None:
        code, out = self.run_filter(spec(json_body(REAL)), [])
        self.assertEqual(code, 0, out)

    # failing cases
    def test_real_base_schema_with_exempt_id_fails(self) -> None:
        for change_id in (NEW_REQUIRED, NARROWED):
            with self.subTest(change_id=change_id):
                code, out = self.run_filter(spec(json_body(REAL)), [entry(change_id)])
                self.assertEqual(code, 1, out)
                self.assertIn("BREAKING:", out)

    def test_ref_to_real_schema_fails(self) -> None:
        base = spec(json_body({"$ref": "#/components/schemas/R"}), components={"R": REAL})
        code, out = self.run_filter(base, [entry(NEW_REQUIRED)])
        self.assertEqual(code, 1, out)

    def test_composed_or_extra_keys_are_not_placeholders(self) -> None:
        for schema in ({"allOf": [PLACEHOLDER]}, {"type": "object", "properties": {}},
                       {"type": "object", "additionalProperties": True}, {}):
            with self.subTest(schema=schema):
                code, out = self.run_filter(spec(json_body(schema)), [entry(NEW_REQUIRED)])
                self.assertEqual(code, 1, out)

    def test_two_content_types_one_typed_fails(self) -> None:
        content = {"application/json": {"schema": PLACEHOLDER},
                   "multipart/form-data": {"schema": REAL}}
        code, out = self.run_filter(spec(content), [entry(NEW_REQUIRED)])
        self.assertEqual(code, 1, out)

    def test_operation_missing_in_base_fails(self) -> None:
        code, out = self.run_filter(spec(json_body(PLACEHOLDER)),
                                    [entry(NEW_REQUIRED, path="/v1/other")])
        self.assertEqual(code, 1, out)

    def test_no_request_body_in_base_fails(self) -> None:
        code, out = self.run_filter(spec(None), [entry(NEW_REQUIRED)])
        self.assertEqual(code, 1, out)

    def test_non_exempt_err_fails_even_on_placeholder(self) -> None:
        code, out = self.run_filter(spec(json_body(PLACEHOLDER)),
                                    [entry(NEW_REQUIRED), entry("api-path-removed-without-deprecation")])
        self.assertEqual(code, 1, out)
        self.assertIn("1 breaking change(s), 1 ignored.", out)

    # malformed input
    def test_non_list_output_fails(self) -> None:
        for changes in ({"changes": []}, None, "text"):
            with self.subTest(changes=changes):
                code, out = self.run_filter(spec(json_body(PLACEHOLDER)), changes)
                self.assertNotEqual(code, 0, out)

    def test_entry_without_int_level_fails(self) -> None:
        for bad in ({k: v for k, v in entry(NEW_REQUIRED).items() if k != "level"},
                    {**entry(NEW_REQUIRED), "level": "ERR"}, "not-a-dict"):
            with self.subTest(bad=bad):
                code, out = self.run_filter(spec(json_body(PLACEHOLDER)), [bad])
                self.assertNotEqual(code, 0, out)

    def test_empty_or_invalid_output_file_fails(self) -> None:
        for raw in ("", "not json"):
            with self.subTest(raw=raw):
                code, out = self.run_filter(spec(json_body(PLACEHOLDER)), raw, raw_changes=True)
                self.assertNotEqual(code, 0, out)

    def test_wrong_argument_count_fails(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(contract_filter.main(["contract_filter.py"]), 2)


if __name__ == "__main__":
    unittest.main()
