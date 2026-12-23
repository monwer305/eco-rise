"""Tests for the contract check (bbt/contract.py): responses against openapi.json."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

import httpx
import pytest
import respx

from bbt.cli import main
from bbt.contract import DEFAULT_SPEC, Contract
from bbt.runner import Config, Runner

BASE = "http://api.test"
ITEM_ID = "0b1f8a6e-3c1e-4a8e-9b1a-1d2e3f4a5b6c"

SPEC = {
    "openapi": "3.1.0",
    "paths": {
        "/v1/things": {
            "post": {
                "requestBody": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/NewThing"}}}},
                "responses": {
                    "201": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/Thing"}}}},
                    "422": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
                },
            }
        },
        "/v1/things/mine": {
            "get": {
                "responses": {
                    "200": {"content": {"application/json": {"schema": {"type": "array", "items": {"type": "string"}}}}}
                }
            }
        },
        "/v1/things/{thing_id}": {
            "get": {
                "responses": {
                    "200": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/Thing"}}}},
                    "default": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}},
                }
            },
            "delete": {"responses": {"204": {"description": "gone"}}},
        },
    },
    "components": {
        "schemas": {
            "NewThing": {
                "type": "object",
                "properties": {"name": {"type": "string", "minLength": 1}},
                "required": ["name"],
            },
            "Thing": {
                "type": "object",
                "properties": {
                    "id": {"type": "string", "format": "uuid"},
                    "name": {"type": "string"},
                    "tags": {"anyOf": [{"type": "object", "additionalProperties": {"type": "number"}}, {"type": "null"}]},
                    "owner": {"anyOf": [{"$ref": "#/components/schemas/Owner"}, {"type": "null"}]},
                },
                "required": ["id", "name"],
            },
            "Owner": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
            "Error": {
                "type": "object",
                "properties": {"error": {"type": "object", "properties": {"code": {"type": "string"}}}},
                "required": ["error"],
            },
        }
    },
}

THING = {"id": ITEM_ID, "name": "bike", "tags": {"co2_kg": 1.5}, "owner": {"name": "ana"}}


def response(method: str, path: str, status: int, body=None, sent=None) -> httpx.Response:
    request = httpx.Request(method, BASE + path, json=sent)
    if body is None:
        return httpx.Response(status, request=request)
    return httpx.Response(status, json=body, request=request)


@pytest.fixture
def contract() -> Contract:
    return Contract(SPEC, BASE)


def test_a_matching_response_passes_and_is_counted(contract):
    assert contract.check(response("GET", f"/v1/things/{ITEM_ID}", 200, THING)) == []
    assert contract.check(response("DELETE", f"/v1/things/{ITEM_ID}", 204)) == []
    assert (contract.checked, contract.skipped) == (2, 0)


def test_undocumented_status_fails_unless_there_is_a_default(contract):
    problems = contract.check(response("POST", "/v1/things", 409, {"error": {"code": "conflict"}}))
    assert problems and "status 409 is not documented" in problems[0]
    # GET /v1/things/{id} has a default: any error in the error format passes
    assert contract.check(response("GET", f"/v1/things/{ITEM_ID}", 404, {"error": {"code": "not_found"}})) == []


def test_wrong_type_or_missing_field_fails(contract):
    problems = contract.check(response("GET", f"/v1/things/{ITEM_ID}", 200, {**THING, "name": 3}))
    assert any("at name" in p for p in problems)
    problems = contract.check(response("GET", f"/v1/things/{ITEM_ID}", 200, {"id": ITEM_ID}))
    assert any("missing required field(s) ['name']" in p for p in problems)


def test_objects_are_closed_during_the_check_even_nested_and_through_refs(contract):
    problems = contract.check(response("GET", f"/v1/things/{ITEM_ID}", 200, {**THING, "secret": 1}))
    assert any("undocumented field(s) ['secret']" in p for p in problems)
    nested = {**THING, "owner": {"name": "ana", "email": "a@example.com"}}
    assert any("at owner: undocumented field(s) ['email']" in p for p in contract.check(response("GET", f"/v1/things/{ITEM_ID}", 200, nested)))
    # an explicit additionalProperties (a map of numbers) still allows any key
    assert contract.check(response("GET", f"/v1/things/{ITEM_ID}", 200, {**THING, "tags": {"anything": 2}})) == []
    # the error body's nested object is closed too
    assert contract.check(response("GET", f"/v1/things/{ITEM_ID}", 500, {"error": {"code": "x", "trace": "..."}}))


FORMATS = {
    "openapi": "3.1.0",
    "paths": {
        "/v1/stamp": {
            "get": {
                "responses": {
                    "200": {
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "at": {"type": "string", "format": "date-time"},
                                        "link": {"type": "string", "format": "uri"},
                                        "day": {"type": "string", "format": "date"},
                                    },
                                }
                            }
                        }
                    }
                }
            }
        }
    },
}


def test_formats_are_checked(contract):
    problems = contract.check(response("GET", f"/v1/things/{ITEM_ID}", 200, {**THING, "id": "not-a-uuid"}))
    assert any("at id" in p and "uuid" in p for p in problems)
    stamps = Contract(FORMATS, BASE)
    good = {"at": "2026-12-22T10:00:00.123456Z", "link": "https://example.com/a.webp", "day": "2026-12-22"}
    assert stamps.check(response("GET", "/v1/stamp", 200, good)) == []
    for field, bad in (("at", "2026-12-22 10:00"), ("at", "2026-12-22"), ("link", "not a uri"), ("day", "22.12.2026")):
        problems = stamps.check(response("GET", "/v1/stamp", 200, {**good, field: bad}))
        assert any(f"at {field}" in p and "format" in p for p in problems), (field, bad)


def test_messages_never_quote_the_checked_value(contract):
    """Bodies carry tokens and passwords; failures reach the console, CI logs and JUnit."""
    secret = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJ4In0.c2lnbmF0dXJl"
    bodies = [
        {**THING, "name": {"token": secret}},  # wrong type
        {**THING, "id": secret},  # wrong format
        {**THING, "secret": secret},  # undocumented field
        {**THING, "owner": {"name": secret, "password": secret}},  # nested, through anyOf
    ]
    for body in bodies:
        problems = contract.check(response("GET", f"/v1/things/{ITEM_ID}", 200, body))
        assert problems
        assert not any(secret in p for p in problems), problems
    request = contract.check(
        response("POST", "/v1/things", 201, THING), request_json={"name": 12345678}, check_request=True
    )
    assert request and not any("12345678" in p for p in request)


def test_a_fixed_path_wins_over_a_templated_one(contract):
    assert contract.check(response("GET", "/v1/things/mine", 200, ["a"])) == []


def test_bodies_must_be_what_the_status_documents(contract):
    assert any("none is documented" in p for p in contract.check(response("DELETE", f"/v1/things/{ITEM_ID}", 204, {"x": 1})))
    not_json = httpx.Response(200, text="<html>", request=httpx.Request("GET", f"{BASE}/v1/things/{ITEM_ID}"))
    assert any("documented as JSON" in p for p in contract.check(not_json))


def test_request_body_checked_on_success_only_and_open(contract):
    created = THING
    bad = response("POST", "/v1/things", 201, created, sent={"name": ""})
    assert any("request" in p and "at name" in p for p in contract.check(bad, request_json={"name": ""}, check_request=True))
    extra = {"name": "bike", "colour": "red"}  # clients may send more
    assert contract.check(response("POST", "/v1/things", 201, created), request_json=extra, check_request=True) == []
    # a refused request isn't checked (steps send invalid bodies on purpose)
    refused = response("POST", "/v1/things", 422, {"error": {"code": "validation_error"}})
    assert contract.check(refused, request_json={"name": ""}, check_request=True) == []
    # nor one the step didn't send as json
    assert contract.check(bad, request_json={"name": ""}, check_request=False) == []


def test_paths_not_in_the_spec_and_other_hosts_are_skipped(contract):
    assert contract.check(response("GET", "/internal/x", 200, {"anything": True})) == []
    picture = httpx.Response(200, content=b"RIFF", request=httpx.Request("GET", f"http://storage.test/v1/things/{ITEM_ID}"))
    assert contract.check(picture) == []
    assert (contract.checked, contract.skipped) == (0, 2)


def test_a_base_url_path_prefix_is_stripped():
    contract = Contract(SPEC, "http://api.test/api")
    request = httpx.Request("GET", f"http://api.test/api/v1/things/{ITEM_ID}")
    assert contract.check(httpx.Response(200, json={**THING, "x": 1}, request=request))
    assert contract.checked == 1


def test_the_gateway_spec_loads_and_resolves():
    contract = Contract.load(DEFAULT_SPEC, BASE)
    ok = response("GET", "/health", 200, {"status": "ok"})
    assert contract.check(ok) == []
    error = {"error": {"code": "unauthorized", "message": "Not authenticated"}}
    assert contract.check(response("GET", "/v1/users/me", 401, error)) == []
    assert contract.check(response("GET", "/v1/users/me", 401, {"detail": "Not authenticated"}))
    assert contract.checked == 3


# --- in the runner ------------------------------------------------------------------------


def _suite(tmp_path: Path, steps: str) -> Path:
    path = tmp_path / "suite.yaml"
    path.write_text(textwrap.dedent("name: contract\ntests:\n") + textwrap.indent(textwrap.dedent(steps), "  "))
    return path


@respx.mock
def test_runner_fails_a_step_whose_response_breaks_the_contract(tmp_path):
    respx.get(f"{BASE}/v1/things/{ITEM_ID}").mock(return_value=httpx.Response(200, json={**THING, "extra": 1}))
    respx.post(f"{BASE}/v1/things").mock(return_value=httpx.Response(201, json=THING))
    suite = _suite(
        tmp_path,
        f"""
        - name: drifted
          request: {{method: GET, path: /v1/things/{ITEM_ID}}}
          expect: {{status: 200}}
        - name: bad request accepted
          request: {{method: POST, path: /v1/things, json: {{name: ""}}}}
          expect: {{status: 201}}
        - name: garbage body only gets the response check
          request: {{method: POST, path: /v1/things, body: "not json"}}
          expect: {{status: 201}}
        """,
    )
    contract = Contract(SPEC, BASE)
    result = Runner(Config(base_url=BASE, variables={}, contract=contract)).run_suite(suite)

    outcomes = {s.name: (s.outcome, s.message) for s in result.steps}
    assert outcomes["drifted"][0] == "failed" and "undocumented field(s) ['extra']" in outcomes["drifted"][1]
    assert outcomes["bad request accepted"][0] == "failed" and "request" in outcomes["bad request accepted"][1]
    assert outcomes["garbage body only gets the response check"][0] == "passed"
    assert contract.checked == 3


@respx.mock
def test_cli_reports_the_count_and_can_skip_the_check(tmp_path, capsys):
    spec = tmp_path / "openapi.json"
    spec.write_text(json.dumps(SPEC))
    respx.get(f"{BASE}/v1/things/{ITEM_ID}").mock(return_value=httpx.Response(200, json={**THING, "extra": 1}))
    suite = _suite(tmp_path, f"- request: {{method: GET, path: /v1/things/{ITEM_ID}}}\n  expect: {{status: 200}}\n")

    assert main(["--base-url", BASE, "--suites", str(suite), "--openapi", str(spec)]) == 1
    assert "Contract: 1 responses checked" in capsys.readouterr().out

    assert main(["--base-url", BASE, "--suites", str(suite), "--no-contract"]) == 0
    assert "Contract: not checked" in capsys.readouterr().out


def test_cli_stops_when_the_spec_is_missing(tmp_path, capsys):
    suite = _suite(tmp_path, "- request: {method: GET, path: /x}\n")
    assert main(["--base-url", BASE, "--suites", str(suite), "--openapi", str(tmp_path / "nope.json")]) == 2
    assert "--no-contract" in capsys.readouterr().err


@respx.mock
def test_contract_failures_are_not_excused_by_xfail(tmp_path):
    respx.get(f"{BASE}/v1/things/{ITEM_ID}").mock(return_value=httpx.Response(200, json={**THING, "extra": 1}))
    respx.get(f"{BASE}/v1/things/mine").mock(return_value=httpx.Response(200, json=["a"]))
    suite = _suite(
        tmp_path,
        f"""
        - name: known bug, but the answer also drifted
          xfail: "known issue"
          request: {{method: GET, path: /v1/things/{ITEM_ID}}}
          expect: {{status: 200, body: {{name: car}}}}
        - name: known bug, matching answer
          xfail: "known issue"
          request: {{method: GET, path: /v1/things/mine}}
          expect: {{status: 201}}
        - name: drift in a verify step
          request: {{method: GET, path: /v1/things/mine}}
          expect: {{status: 200}}
          verify:
            - request: {{method: GET, path: /v1/things/{ITEM_ID}}}
              expect: {{status: 200}}
        """,
    )
    result = Runner(Config(base_url=BASE, variables={}, contract=Contract(SPEC, BASE))).run_suite(suite)

    outcomes = {s.name: (s.outcome, s.message) for s in result.steps}
    drifted = outcomes["known bug, but the answer also drifted"]
    assert drifted[0] == "failed" and "undocumented field(s) ['extra']" in drifted[1] and "and expect" in drifted[1]
    assert outcomes["known bug, matching answer"][0] == "xfailed"
    assert outcomes["drift in a verify step"][0] == "failed"
    assert "verify" in outcomes["drift in a verify step"][1]
