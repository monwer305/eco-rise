"""GET /v1/community/recent: the cached public list of recent groups, with activity names added."""

from __future__ import annotations

import asyncio
import uuid

import httpx
import pytest
import respx
from httpx import Response

from app.config_utils import ConfigMapper
from app.services import community_recent
from tests.conftest import ACTIVITY, LEADERBOARD
from tests.test_openapi_schemas import _assert_valid, _response_schema

RECENT_URL = f"{LEADERBOARD}/community/recent"
CATALOGUE = f"{ACTIVITY}/activities/"
BIKE, BOTTLE, GONE = (str(uuid.uuid4()) for _ in range(3))


def _groups(n: int) -> list[dict]:
    """n groups: BIKE, BOTTLE and GONE first (in the service's order), then other activities."""
    ids = [BIKE, BOTTLE, GONE] + [str(uuid.uuid4()) for _ in range(max(0, n - 3))]
    return [{"activity_id": i, "people": 3 + k, "window": "last_hour" if k < 2 else "earlier"}
            for k, i in enumerate(ids[:n])]


def _page(items: list[dict]) -> Response:
    return Response(200, json={"items": items, "total": len(items), "limit": 20, "offset": 0})


def _catalogue() -> Response:
    items = [{"id": BIKE, "title": "Bike to work", "category": "ENERGY"},
             {"id": BOTTLE, "title": "Refill a bottle", "category": "WASTE"}]
    return Response(200, json={"items": items, "total": 2, "limit": 200, "offset": 0})


@pytest.fixture
def spec(app) -> dict:
    return app.openapi()


@pytest.mark.asyncio
@respx.mock
async def test_recent_adds_names_keeps_order_and_unknown_activities(client, spec):
    upstream = respx.get(RECENT_URL).mock(return_value=_page(_groups(3)))
    respx.get(CATALOGUE).mock(return_value=_catalogue())

    response = await client.get("/v1/community/recent", headers={"Authorization": "Bearer whatever"})

    assert response.status_code == 200
    body = response.json()
    assert body == {"items": [
        {"activity_id": BIKE, "people": 3, "window": "last_hour", "title": "Bike to work", "category": "ENERGY"},
        {"activity_id": BOTTLE, "people": 4, "window": "last_hour", "title": "Refill a bottle", "category": "WASTE"},
        {"activity_id": GONE, "people": 5, "window": "earlier", "title": None, "category": None},  # kept, in place
    ], "total": 3, "limit": 10, "offset": 0}
    sent = upstream.calls.last.request
    assert sent.url.params["limit"] == "20"  # the longest list, sliced here
    assert "authorization" not in sent.headers  # the same for everyone: the token is ignored
    _assert_valid(spec, _response_schema(spec, "/v1/community/recent", "get", 200), body)


@pytest.mark.asyncio
@respx.mock
async def test_recent_is_cached_once_and_sliced_per_limit(client):
    upstream = respx.get(RECENT_URL).mock(return_value=_page(_groups(20)))
    respx.get(CATALOGUE).mock(return_value=_catalogue())

    answers = [(await client.get("/v1/community/recent", params=p)).json() for p in ({}, {"limit": 1}, {"limit": 20})]

    assert [len(a["items"]) for a in answers] == [10, 1, 20]
    assert [(a["total"], a["limit"], a["offset"]) for a in answers] == [(10, 10, 0), (1, 1, 0), (20, 20, 0)]
    assert answers[2]["items"][:10] == answers[0]["items"]
    assert upstream.call_count == 1


@pytest.mark.asyncio
@respx.mock
async def test_concurrent_requests_fetch_once(client):
    async def slow(_request: httpx.Request) -> Response:
        await asyncio.sleep(0.05)
        return _page(_groups(2))

    upstream = respx.get(RECENT_URL).mock(side_effect=slow)
    respx.get(CATALOGUE).mock(return_value=_catalogue())

    responses = await asyncio.gather(*(client.get("/v1/community/recent") for _ in range(8)))

    assert {r.status_code for r in responses} == {200}
    assert upstream.call_count == 1


@pytest.mark.asyncio
@respx.mock
async def test_recent_cache_expires(client, monkeypatch):
    monkeypatch.setattr(ConfigMapper.get(), "COMMUNITY_RECENT_TTL_SECONDS", 0.0)
    upstream = respx.get(RECENT_URL).mock(return_value=_page([]))

    for _ in range(2):
        assert (await client.get("/v1/community/recent")).json() == {"items": [], "total": 0, "limit": 10, "offset": 0}
    assert upstream.call_count == 2


@pytest.mark.asyncio
@respx.mock
async def test_names_unavailable_still_answers(client):
    respx.get(RECENT_URL).mock(return_value=_page(_groups(2)))
    respx.get(CATALOGUE).mock(return_value=Response(500))

    response = await client.get("/v1/community/recent")

    assert response.status_code == 200
    assert [(i["activity_id"], i["title"]) for i in response.json()["items"]] == [(BIKE, None), (BOTTLE, None)]


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("limit", ["0", "21", "-1", "ten", "1.5"])
async def test_bad_limit_is_a_422_without_a_call(client, limit):
    upstream = respx.get(RECENT_URL).mock(return_value=_page([]))

    response = await client.get("/v1/community/recent", params={"limit": limit})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert not upstream.called


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize(
    "upstream, status, code",
    [
        (Response(500, text="Traceback"), 502, "bad_gateway"),
        (httpx.ConnectError("down"), 503, "service_unavailable"),
        (httpx.ReadTimeout("slow"), 504, "gateway_timeout"),
        (Response(429, json={"error": {"code": "rate_limited", "message": "..."}}), 429, "rate_limited"),
        (Response(200, json={"items": "nope"}), 502, "bad_gateway"),
        (Response(200, json={"items": [{"people": 3}]}), 502, "bad_gateway"),
        (Response(200, json={"items": [{"activity_id": BIKE, "people": "3", "window": "earlier"}]}), 502, "bad_gateway"),
        (Response(200, json={"items": [{"activity_id": BIKE, "people": True, "window": "earlier"}]}), 502, "bad_gateway"),
        (Response(200, json={"items": [{"activity_id": BIKE, "people": 3, "window": "now"}]}), 502, "bad_gateway"),
        (Response(200, json={"items": [{"activity_id": "x", "people": 3, "window": "earlier"}]}), 502, "bad_gateway"),
        (Response(200, text="not json"), 502, "bad_gateway"),
    ],
)
async def test_recent_errors_are_mapped_and_not_cached(client, monkeypatch, upstream, status, code):
    monkeypatch.setattr(community_recent, "FAILURE_HOLD_SECONDS", 0.0)
    route = respx.get(RECENT_URL)
    route.mock(side_effect=upstream) if isinstance(upstream, Exception) else route.mock(return_value=upstream)
    respx.get(CATALOGUE).mock(return_value=_catalogue())

    response = await client.get("/v1/community/recent")

    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert "localhost" not in response.text
    route.mock(return_value=_page(_groups(1)))
    assert (await client.get("/v1/community/recent")).json()["items"][0]["title"] == "Bike to work"


@pytest.mark.asyncio
@respx.mock
async def test_only_named_fields_are_passed_on(client):
    leaked = {"activity_id": BIKE, "people": 3, "window": "last_hour", "user_id": str(uuid.uuid4()), "points": 5}
    respx.get(RECENT_URL).mock(return_value=_page([leaked]))
    respx.get(CATALOGUE).mock(return_value=_catalogue())

    item = (await client.get("/v1/community/recent")).json()["items"][0]

    assert item == {"activity_id": BIKE, "people": 3, "window": "last_hour", "title": "Bike to work", "category": "ENERGY"}


@pytest.mark.asyncio
@respx.mock
async def test_a_failure_is_held_briefly_so_queued_requests_dont_each_call(client, monkeypatch):
    async def slow_failure(_request: httpx.Request) -> Response:
        await asyncio.sleep(0.05)
        return Response(500)

    upstream = respx.get(RECENT_URL).mock(side_effect=slow_failure)
    respx.get(CATALOGUE).mock(return_value=_catalogue())

    responses = await asyncio.gather(*(client.get("/v1/community/recent") for _ in range(8)))

    assert [r.status_code for r in responses] == [502] * 8
    assert {r.json()["error"]["code"] for r in responses} == {"bad_gateway"}
    assert upstream.call_count == 1
    monkeypatch.setattr(community_recent, "FAILURE_HOLD_SECONDS", 0.0)  # the hold is over
    upstream.mock(return_value=_page(_groups(1)))
    assert (await client.get("/v1/community/recent")).status_code == 200
    assert upstream.call_count == 2


@pytest.mark.asyncio
@respx.mock
async def test_after_a_failure_the_expired_copy_is_served(client, monkeypatch):
    monkeypatch.setattr(ConfigMapper.get(), "COMMUNITY_RECENT_TTL_SECONDS", 0.0)  # always expired
    upstream = respx.get(RECENT_URL).mock(return_value=_page(_groups(1)))
    respx.get(CATALOGUE).mock(return_value=_catalogue())
    assert (await client.get("/v1/community/recent")).status_code == 200

    upstream.mock(return_value=Response(500))
    assert (await client.get("/v1/community/recent")).status_code == 502  # the refetch's own error
    held = await client.get("/v1/community/recent")  # within the hold: the expired copy, no call

    assert held.status_code == 200
    assert held.json()["items"][0]["activity_id"] == BIKE
    assert upstream.call_count == 2
