"""/v1/me/milestones: the caller's from activity-service, everyone's from community-service."""

from __future__ import annotations

import httpx
import pytest
import respx
from httpx import Response

from tests.conftest import ACTIVITY, LEADERBOARD
from tests.test_openapi_schemas import _assert_valid, _response_schema, spec  # noqa: F401 (fixture)

BEARER = {"Authorization": "Bearer token-abc"}
OWN = {
    "weeks": {"total": 14},
    "personal": [
        {"kind": "impact", "metric": "co2_kg", "threshold": 50, "reached_on": "2026-11-03"},
        {"kind": "logs", "metric": None, "threshold": 100, "reached_on": "2026-11-03"},
    ],
}
SHARED = {
    "reached": [{"metric": "co2_kg", "threshold": 1000, "reached_on": "2026-12-20", "you_were_part": True}],
    "next": [{"metric": "co2_kg", "threshold": 10000, "total": 3120.5}],
}


def _error(status: int, code: str) -> Response:
    return Response(status, json={"error": {"code": code, "message": f"Says {code}"}})


UNAUTHORIZED = _error(401, "unauthorized")
WRONG = [Response(200, text="<html>"), Response(200, json=[]), Response(200, json={}),
         Response(200, json={"weeks": None, "personal": None, "reached": None, "next": None})]
DOWN, SLOW = httpx.ConnectError("down"), httpx.ReadTimeout("slow")


@pytest.fixture
def get(client):
    async def _get(own, shared) -> Response:
        for url, answer in ((f"{ACTIVITY}/activities/my/milestones", own), (f"{LEADERBOARD}/community/me/milestones", shared)):
            respx.get(url).mock(side_effect=[answer, answer])  # a ConnectError is retried once
        return await client.get("/v1/me/milestones?user_id=someone", headers=BEARER)

    return _get


@pytest.mark.asyncio
@respx.mock
async def test_both_parts_in_one_answer(get, spec):  # noqa: F811
    response = await get(Response(200, json=OWN), Response(200, json=SHARED))
    assert (response.status_code, response.json()) == (200, {**OWN, "shared": SHARED, "unavailable": []})
    assert response.headers["Cache-Control"] == "no-store"
    _assert_valid(spec, _response_schema(spec, "/v1/me/milestones", "get", 200), response.json())
    for call in respx.calls:
        assert call.request.headers["authorization"] == BEARER["Authorization"]
        assert not call.request.url.query  # nobody can ask about someone else


@pytest.mark.asyncio
@respx.mock
async def test_a_new_person(get, spec):  # noqa: F811
    body = (await get(Response(200, json={"weeks": {"total": 0}, "personal": []}),
                      Response(200, json={"reached": [], "next": []}))).json()
    assert body == {"weeks": {"total": 0}, "personal": [], "shared": {"reached": [], "next": []}, "unavailable": []}
    _assert_valid(spec, _response_schema(spec, "/v1/me/milestones", "get", 200), body)


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("failure", [DOWN, SLOW, Response(500), _error(404, "not_found"), *WRONG])
async def test_without_activity_service(get, spec, failure):  # noqa: F811
    response = await get(failure, Response(200, json=SHARED))
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json() == {"weeks": None, "personal": None, "shared": SHARED, "unavailable": ["personal"]}
    _assert_valid(spec, _response_schema(spec, "/v1/me/milestones", "get", 200), response.json())


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("failure", [DOWN, SLOW, Response(500), _error(404, "not_found"), UNAUTHORIZED, *WRONG])
async def test_without_community_service_or_with_a_401_only_from_it(get, spec, failure):  # noqa: F811
    response = await get(Response(200, json=OWN), failure)
    assert response.status_code == 200
    assert response.json() == {**OWN, "shared": None, "unavailable": ["shared"]}
    _assert_valid(spec, _response_schema(spec, "/v1/me/milestones", "get", 200), response.json())


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize(("own", "shared", "status"), [
    (UNAUTHORIZED, Response(200, json=SHARED), 401), (UNAUTHORIZED, DOWN, 401), (UNAUTHORIZED, UNAUTHORIZED, 401),
    (DOWN, UNAUTHORIZED, 401), (Response(500), UNAUTHORIZED, 401),
    (DOWN, Response(500), 503), (SLOW, DOWN, 504), (Response(500), SLOW, 502),
    (WRONG[0], WRONG[2], 502), (WRONG[2], UNAUTHORIZED, 401),
])
async def test_when_there_is_nothing_to_answer_with(get, own, shared, status):
    response = await get(own, shared)
    assert response.status_code == status and set(response.json()) == {"error"}


@pytest.mark.asyncio
@respx.mock  # no mocked route: a call to a service would fail the test
async def test_it_needs_a_token(client):
    assert (await client.get("/v1/me/milestones")).status_code == 401
