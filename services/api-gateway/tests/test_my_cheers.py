"""/v1/me/cheers: cheers the caller's logs received, passed through from leaderboard-service
with the activity names added (the same cache as the community feed)."""

from __future__ import annotations

import uuid

import pytest
import respx
from httpx import Response

from tests.conftest import LEADERBOARD
from tests.test_favourites_and_feed_names import BEARER, CATALOGUE, _activity, _catalogue
from tests.test_openapi_schemas import _assert_valid, _response_schema, spec  # noqa: F401 (fixture)


def _cheers_page(*items: dict) -> dict:
    return {"items": list(items), "total": len(items), "limit": 50, "offset": 0, "days": 30,
            "since": "2026-11-24", "cheers": sum(i["cheers"] for i in items), "people": 3}


@pytest.mark.asyncio
@respx.mock
async def test_my_cheers_with_names_token_and_query_passed_on(client, spec):
    bike, gone = str(uuid.uuid4()), str(uuid.uuid4())
    page = _cheers_page(
        {"day": "2026-12-23", "activity_id": bike, "cheers": 12},
        {"day": "2026-12-20", "activity_id": gone, "cheers": 1},
    )
    route = respx.get(f"{LEADERBOARD}/community/me/cheers").mock(return_value=Response(200, json=page))
    respx.get(CATALOGUE).mock(return_value=_catalogue(_activity(bike, "Bike to work", "ENERGY")))

    response = await client.get("/v1/me/cheers", params={"days": 7, "limit": 10}, headers=BEARER)

    assert response.status_code == 200
    body = response.json()
    assert [(i["title"], i["category"], i["cheers"]) for i in body["items"]] == [
        ("Bike to work", "ENERGY", 12), (None, None, 1),  # no longer listed
    ]
    assert (body["cheers"], body["people"], body["days"], body["since"]) == (13, 3, 30, "2026-11-24")
    sent = route.calls.last.request
    assert sent.headers["authorization"] == BEARER["Authorization"]
    assert (sent.url.params["days"], sent.url.params["limit"]) == ("7", "10")
    _assert_valid(spec, _response_schema(spec, "/v1/me/cheers", "get", 200), body)


@pytest.mark.asyncio
@respx.mock
async def test_my_cheers_needs_a_token_and_passes_on_errors(client):
    error = {"error": {"code": "validation_error", "message": "Request is invalid"}}
    route = respx.get(f"{LEADERBOARD}/community/me/cheers").mock(return_value=Response(422, json=error))
    assert (await client.get("/v1/me/cheers")).status_code == 401
    assert route.call_count == 0
    response = await client.get("/v1/me/cheers", params={"days": 999}, headers=BEARER)
    assert response.status_code == 422 and response.json() == error


@pytest.mark.asyncio
@respx.mock
async def test_my_cheers_answers_without_names_when_the_catalogue_is_down(client):
    bike = str(uuid.uuid4())
    respx.get(f"{LEADERBOARD}/community/me/cheers").mock(
        return_value=Response(200, json=_cheers_page({"day": "2026-12-23", "activity_id": bike, "cheers": 2}))
    )
    respx.get(CATALOGUE).mock(return_value=Response(503, json={}))
    response = await client.get("/v1/me/cheers", headers=BEARER)
    assert response.status_code == 200
    assert response.json()["items"][0] == {"day": "2026-12-23", "activity_id": bike, "cheers": 2,
                                                "title": None, "category": None}
