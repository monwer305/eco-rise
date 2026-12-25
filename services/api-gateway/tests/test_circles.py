"""Circles routes: passed through to community-service, which owns every rule (ADR 0013)."""

from __future__ import annotations

import json
import logging
import uuid

import httpx
import pytest
import respx
from httpx import Response

from eco_common.logging import ConsoleFormatter
from tests.conftest import LEADERBOARD

BEARER = {"Authorization": "Bearer token-abc"}
CIRCLE, OTHER = str(uuid.uuid4()), str(uuid.uuid4())

# method, path (the same on the service), body, success status
ROUTES = [
    ("POST", "/circles", {"name": "Us", "time_zone": "Europe/Berlin", "consent_version": 1}, 201),
    ("GET", "/circles", None, 200),
    ("GET", "/circles/reportable", None, 200),
    ("GET", f"/circles/{CIRCLE}", None, 200),
    ("PATCH", f"/circles/{CIRCLE}", {"name": "We"}, 200),
    ("DELETE", f"/circles/{CIRCLE}", None, 204),
    ("GET", f"/circles/{CIRCLE}/members", None, 200),
    ("POST", f"/circles/{CIRCLE}/leave", {"successor_id": OTHER}, 204),
    ("POST", f"/circles/{CIRCLE}/leave", {"report": {"reason": "spam", "member_id": OTHER}}, 204),
    ("POST", f"/circles/{CIRCLE}/leave", None, 204),
    ("PUT", f"/circles/{CIRCLE}/pair-totals", {"show": True, "other_member_id": OTHER}, 200),
    ("PUT", f"/circles/{CIRCLE}/invite", None, 200),
    ("DELETE", f"/circles/{CIRCLE}/invite", None, 204),
    ("POST", "/circles/invites/preview", {"code": "ABCD"}, 200),
    ("POST", "/circles/join", {"code": "ABCD", "consent_version": 1}, 201),
    ("POST", "/circles/join", {"code": "ABCD", "consent_version": 1}, 200),
    ("DELETE", f"/circles/{CIRCLE}/members/{OTHER}", None, 204),
    ("GET", f"/circles/{CIRCLE}/removals", None, 200),
    ("DELETE", f"/circles/{CIRCLE}/removals/{OTHER}", None, 204),
    ("POST", f"/circles/{CIRCLE}/members/{OTHER}/block", None, 204),
    ("GET", "/blocks", None, 200),
    ("DELETE", f"/blocks/{OTHER}", None, 204),
    ("POST", f"/circles/{CIRCLE}/reports", {"reason": "spam", "member_id": OTHER}, 204),
    ("POST", f"/circles/{CIRCLE}/challenges", {"activity_id": OTHER, "target": 100, "days": 31}, 201),
    ("DELETE", f"/circles/{CIRCLE}/challenges/{OTHER}", None, 204),
    ("GET", "/admin/circles/reports", None, 200),
    ("POST", f"/admin/circles/reports/{OTHER}/handled", None, 204),
    ("DELETE", f"/admin/circles/{CIRCLE}", None, 204),
]
every_route = pytest.mark.parametrize(("method", "path", "body", "status"), ROUTES)


def _mock(method: str, path: str, answer: Response) -> respx.Route:
    return respx.route(method=method, url=f"{LEADERBOARD}{path}").mock(return_value=answer)


@pytest.mark.asyncio
@respx.mock
@every_route
async def test_requests_and_answers_pass_through(client, method, path, body, status):
    answer = Response(204) if status == 204 else Response(status, json={"as": "it came"})
    route = _mock(method, path, answer)
    response = await client.request(method, f"/v1{path}?limit=5", headers=BEARER, json=body)
    assert (response.status_code, response.content) == (status, answer.content)
    sent = route.calls.last.request
    assert sent.url.params["limit"] == "5" and sent.headers["authorization"] == "Bearer token-abc"
    assert (json.loads(sent.content) if sent.content else None) == body


@pytest.mark.asyncio
@respx.mock
@every_route
async def test_errors_pass_through(client, method, path, body, status):
    """Also the plain 404 of a service with circles switched off."""
    for code, name, headers in ((404, "not_found", {}), (409, "some_conflict", {}), (429, "rate_limited", {"Retry-After": "60"})):
        error = {"error": {"code": name, "message": "As the service says"}}
        _mock(method, path, Response(code, json=error, headers=headers))
        response = await client.request(method, f"/v1{path}", headers=BEARER, json=body)
        assert (response.status_code, response.json()) == (code, error)
        assert response.headers.get("Retry-After") == headers.get("Retry-After")


@pytest.mark.asyncio
@respx.mock  # no mocked route: a call to the service would fail the test
@every_route
async def test_no_token_or_a_bad_id_never_reaches_the_service(client, method, path, body, status):
    assert (await client.request(method, f"/v1{path}", json=body)).status_code == 401
    for known in (CIRCLE, OTHER):
        if known in path:
            bad = path.replace(known, "not-a-uuid")
            assert (await client.request(method, f"/v1{bad}", headers=BEARER, json=body)).status_code == 422


@pytest.mark.asyncio
@respx.mock
async def test_only_a_deliberate_503_passes_through(client):
    names, activities = "names_unavailable", "activities_unavailable"
    for path, own, others in (
        ("/circles", names, activities), ("/circles/invites/preview", names, activities),
        ("/circles/join", names, activities), (f"/circles/{CIRCLE}/challenges", activities, names),
    ):
        for code, status in ((own, 503), (others, 502), ("service_unavailable", 502)):
            _mock("POST", path, Response(503, json={"error": {"code": code, "message": "Later"}}))
            response = await client.post(f"/v1{path}", headers=BEARER, json={})
            assert response.status_code == status
            assert (response.json()["error"]["code"] == code) == (status == 503)


@pytest.mark.asyncio
@respx.mock
async def test_invites_and_reports_are_never_cached(client):
    for method, path in (("PUT", f"/circles/{CIRCLE}/invite"), ("GET", "/admin/circles/reports")):
        _mock(method, path, Response(200, json={}, headers={"Cache-Control": "no-store"}))
        response = await client.request(method, f"/v1{path}", headers=BEARER)
        assert response.headers["Cache-Control"] == "no-store"
    for status in (200, 404):
        _mock("POST", "/circles/invites/preview", Response(status, json={}))  # the service doesn't say so
        preview = await client.post("/v1/circles/invites/preview", headers=BEARER, json={"code": "X"})
        assert preview.headers["Cache-Control"] == "no-store"


@pytest.mark.asyncio
@respx.mock
async def test_the_invite_code_stays_out_of_logs_and_errors(client, app, caplog):
    code = "SECRETC0DE234567"
    caplog.set_level(logging.DEBUG)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(caplog.handler, "formatter", ConsoleFormatter())  # shows the extras too
        for path in ("/circles/invites/preview", "/circles/join"):
            for answer in (Response(404, json={}), Response(500, text="boom"), httpx.ConnectError("down")):
                respx.post(f"{LEADERBOARD}{path}").mock(side_effect=[answer, answer])
                response = await client.post(f"/v1{path}", headers=BEARER, json={"code": code})
                assert response.status_code in (404, 502, 503) and code not in response.text
    assert "Request handled" in caplog.text and code not in caplog.text
    # And no route takes one anywhere but in a body.
    for path, item in app.openapi()["paths"].items():
        for operation in item.values():
            assert "code" not in [p["name"] for p in operation.get("parameters", [])], path


def _properties(schemas: dict, name: str, seen: set[str]) -> set[str]:
    """Every property name in a schema, and in the ones it refers to."""
    if name in seen:
        return set()
    seen.add(name)
    found = set(schemas[name].get("properties", {}))
    for ref in json.dumps(schemas[name]).split("#/components/schemas/")[1:]:
        found |= _properties(schemas, ref.split('"')[0], seen)
    return found


def test_only_the_operators_answer_has_user_ids(app):
    spec = app.openapi()
    checked = 0
    for path, item in spec["paths"].items():
        if path.startswith(("/v1/circles", "/v1/blocks")):
            for ref in json.dumps([op["responses"] for op in item.values()]).split("#/components/schemas/")[1:]:
                properties = _properties(spec["components"]["schemas"], ref.split('"')[0], set())
                assert properties and not [p for p in properties if "user" in p], path
                checked += 1
    assert checked
    report = spec["components"]["schemas"]["CircleReport"]["properties"]
    assert {p for p in report if "user" in p} == {"reporter_user_id", "reported_user_id"}


@pytest.mark.asyncio
@respx.mock
async def test_the_key_goes_down_and_the_replay_comes_back(client):
    circle = {"id": CIRCLE}
    route = _mock("POST", "/circles", Response(200, json=circle, headers={"Idempotent-Replayed": "true"}))
    response = await client.post("/v1/circles", headers={**BEARER, "Idempotency-Key": "key-1"}, json={"name": "Us"})
    assert route.calls.last.request.headers["idempotency-key"] == "key-1"
    assert (response.status_code, response.json(), response.headers["Idempotent-Replayed"]) == (200, circle, "true")
