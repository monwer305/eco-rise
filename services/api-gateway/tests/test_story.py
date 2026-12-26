"""/v1/me/story: community-service's story of the last full week, with the activities' names."""

from __future__ import annotations

import copy

import httpx
import pytest
import respx
from httpx import Response

from tests.conftest import ACTIVITY, LEADERBOARD
from tests.test_openapi_schemas import _assert_valid, _response_schema, spec  # noqa: F401 (fixture)

BEARER = {"Authorization": "Bearer token-abc"}
BIKE, RETIRED = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
STORY = {
    "week": {"starts_on": "2026-12-14", "ends_on": "2026-12-20"},
    "together": {"people": 214, "logs": 903, "impact": {"co2_kg": 512.4},
                 "activities": [{"activity_id": BIKE, "people": 80}, {"activity_id": RETIRED, "people": 12}]},
    "shared_milestones": [{"metric": "co2_kg", "threshold": 1000, "you_were_part": True}],
    "your_part": {"logs": 4, "activities": 2, "impact": {"co2_kg": 3.1}, "cheers_received": 5},
}
QUIET = {**STORY, "together": None, "shared_milestones": [], "your_part": None}
CATALOGUE = Response(200, json={"items": [{"id": BIKE, "title": "Bike ride", "category": "TRANSPORT"}], "total": 1})


@pytest.fixture
def get(client):
    async def _get(answer, catalogue=CATALOGUE) -> Response:
        # A connection error is retried once
        respx.get(f"{LEADERBOARD}/community/me/story").mock(side_effect=[answer, answer])
        respx.get(f"{ACTIVITY}/activities/").mock(side_effect=[catalogue, catalogue])
        return await client.get("/v1/me/story?user_id=someone&week=2026-12-07", headers=BEARER)

    return _get


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize(("catalogue", "title", "category"), [
    (CATALOGUE, "Bike ride", "TRANSPORT"), (Response(500), None, None), (httpx.ConnectError("down"), None, None)])
async def test_the_story_with_names_if_there_are_any(get, spec, catalogue, title, category):  # noqa: F811
    response = await get(Response(200, json=STORY), catalogue)
    expected = copy.deepcopy(STORY)
    expected["together"]["activities"] = [
        {"activity_id": BIKE, "people": 80, "title": title, "category": category},
        {"activity_id": RETIRED, "people": 12, "title": None, "category": None}]
    assert (response.status_code, response.json()) == (200, expected)
    assert response.headers["Cache-Control"] == "no-store"
    _assert_valid(spec, _response_schema(spec, "/v1/me/story", "get", 200), response.json())
    call = respx.calls[0].request
    assert call.headers["authorization"] == BEARER["Authorization"] and not call.url.query


@pytest.mark.asyncio
@respx.mock
async def test_a_field_nobody_documented_stays_inside(get):
    more = copy.deepcopy(STORY)
    for part in (more, more["week"], more["together"], more["together"]["activities"][0],
                 more["shared_milestones"][0], more["your_part"]):
        part["user_id"] = "leak"
    response = await get(Response(200, json=more))
    assert response.status_code == 200 and "leak" not in response.text and "user_id" not in response.text


@pytest.mark.asyncio
@respx.mock
async def test_a_quiet_week(get, spec):  # noqa: F811
    response = await get(Response(200, json=QUIET))
    assert (response.status_code, response.json()) == (200, QUIET)
    _assert_valid(spec, _response_schema(spec, "/v1/me/story", "get", 200), response.json())
    assert len(respx.calls) == 1  # no names to look up


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize(("answer", "status"), [
    (Response(401, json={"error": {"code": "unauthorized", "message": "Not authenticated"}}), 401),
    (Response(500), 502), (httpx.ConnectError("down"), 503), (httpx.ReadTimeout("slow"), 504),
    (Response(200, text="<html>"), 502), (Response(200, json=[]), 502), (Response(200, json=None), 502),
    (Response(200, json={}), 502), (Response(200, json={**STORY, "together": "much"}), 502),
    (Response(200, json={**STORY, "together": {"activities": [5]}}), 502),
    (Response(200, json={"together": None}), 502), (Response(200, json={**STORY, "your_part": {}}), 502),
])
async def test_failures_are_the_answer(get, answer, status):
    response = await get(answer)
    assert response.status_code == status and set(response.json()) == {"error"}


@pytest.mark.asyncio
@respx.mock  # no mocked route: a call to a service would fail the test
async def test_it_needs_a_token(client):
    assert (await client.get("/v1/me/story")).status_code == 401
