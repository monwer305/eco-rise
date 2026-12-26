"""The community goal: the cached public read, admin writes, and a new log's goal_contribution."""

from __future__ import annotations

import asyncio
import time
import uuid

import httpx
import pytest
import respx
from httpx import Response

from app.config_utils import ConfigMapper
from app.services.registry import get_goal_cache
from tests.conftest import ACTIVITY, LEADERBOARD
from tests.test_openapi_schemas import _assert_valid, _response_schema

BEARER = {"Authorization": "Bearer admin-token"}
GOAL_ID = str(uuid.uuid4())
GOAL = {"id": GOAL_ID, "title": "A tonne together", "metric": "co2_kg", "target": 1000.0,
        "starts_on": "2026-12-01", "ends_on": "2026-12-31", "progress": 412.5, "progress_shown": True,
        "state": "in_progress"}
GOAL_URL = f"{LEADERBOARD}/community/goal"
ADMIN_URL = f"{LEADERBOARD}/admin/community/goals"
CREATE = {"title": "A tonne together", "metric": "co2_kg", "target": 1000, "starts_on": "2026-12-01",
          "ends_on": "2026-12-31"}


@pytest.fixture
def spec(app) -> dict:
    return app.openapi()


def _error(code: str) -> dict:
    return {"error": {"code": code, "message": "..."}}


@pytest.mark.asyncio
@respx.mock
async def test_goal_is_proxied_and_cached(client, spec):
    route = respx.get(GOAL_URL).mock(return_value=Response(200, json={"goal": GOAL}))

    first = await client.get("/v1/community/goal", headers=BEARER)
    second = await client.get("/v1/community/goal")

    assert first.status_code == second.status_code == 200
    assert first.json() == second.json() == {"goal": GOAL}
    assert route.call_count == 1  # the second answer came from the cache
    assert "authorization" not in route.calls.last.request.headers  # the same for everyone
    _assert_valid(spec, _response_schema(spec, "/v1/community/goal", "get", 200), first.json())


@pytest.mark.asyncio
@respx.mock
async def test_goal_cache_expires(client, monkeypatch):
    monkeypatch.setattr(ConfigMapper.get(), "COMMUNITY_GOAL_TTL_SECONDS", 0.0)
    route = respx.get(GOAL_URL).mock(return_value=Response(200, json={"goal": None}))

    for _ in range(2):
        assert (await client.get("/v1/community/goal")).json() == {"goal": None}
    assert route.call_count == 2


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize(
    "upstream, status, code",
    [
        (Response(500, text="Traceback"), 502, "bad_gateway"),
        (httpx.ConnectError("down"), 503, "service_unavailable"),
        (httpx.ReadTimeout("slow"), 504, "gateway_timeout"),
        (Response(429, json=_error("rate_limited")), 429, "rate_limited"),
        (Response(200, json=["not", "a", "goal"]), 502, "bad_gateway"),
    ],
)
async def test_goal_errors_are_mapped_and_not_cached(client, upstream, status, code):
    route = respx.get(GOAL_URL)
    route.mock(side_effect=upstream) if isinstance(upstream, Exception) else route.mock(return_value=upstream)

    response = await client.get("/v1/community/goal")

    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert "localhost" not in response.text
    route.mock(return_value=Response(200, json={"goal": GOAL}))
    assert (await client.get("/v1/community/goal")).json() == {"goal": GOAL}


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("method, path, url", [
    ("POST", "/v1/admin/community/goals", ADMIN_URL),
    ("PATCH", f"/v1/admin/community/goals/{GOAL_ID}", f"{ADMIN_URL}/{GOAL_ID}"),
])
async def test_a_goal_write_passes_through_and_drops_the_cache(client, method, path, url):
    reads = respx.get(GOAL_URL).mock(return_value=Response(200, json={"goal": None}))
    write = respx.route(method=method, url=url).mock(return_value=Response(201 if method == "POST" else 200, json=GOAL))
    await client.get("/v1/community/goal")

    response = await client.request(method, path, headers=BEARER, json=CREATE)

    assert response.status_code == (201 if method == "POST" else 200)
    assert response.json() == GOAL
    sent = write.calls.last.request
    assert sent.headers["authorization"] == BEARER["Authorization"]  # unchanged: leaderboard checks the role
    assert sent.content == httpx.Request("POST", "/", json=CREATE).content
    reads.mock(return_value=Response(200, json={"goal": GOAL}))
    assert (await client.get("/v1/community/goal")).json() == {"goal": GOAL}
    assert reads.call_count == 2


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("status, code", [
    (403, "forbidden"), (409, "goal_overlap"), (409, "goal_ended"), (422, "validation_error"), (404, "not_found"),
])
async def test_goal_write_refusals_pass_through_and_keep_the_cache(client, status, code):
    reads = respx.get(GOAL_URL).mock(return_value=Response(200, json={"goal": GOAL}))
    respx.patch(f"{ADMIN_URL}/{GOAL_ID}").mock(return_value=Response(status, json=_error(code)))
    respx.post(ADMIN_URL).mock(return_value=Response(status, json=_error(code)))
    await client.get("/v1/community/goal")

    for method, path in (("POST", "/v1/admin/community/goals"), ("PATCH", f"/v1/admin/community/goals/{GOAL_ID}")):
        response = await client.request(method, path, headers=BEARER, json={"title": "x"})
        assert response.status_code == status
        assert response.json()["error"]["code"] == code

    await client.get("/v1/community/goal")
    assert reads.call_count == 1


@pytest.mark.asyncio
@respx.mock
async def test_goal_admin_needs_a_token_and_a_uuid(client):
    write = respx.route(url__startswith=ADMIN_URL).mock(return_value=Response(201, json=GOAL))

    assert (await client.post("/v1/admin/community/goals", json=CREATE)).status_code == 401
    assert (await client.patch("/v1/admin/community/goals/abc", headers=BEARER, json={})).status_code == 422
    assert not write.called


@pytest.mark.asyncio
@respx.mock
async def test_a_read_that_started_before_a_write_isnt_kept(app):
    cache = get_goal_cache()

    def during_read(_request: httpx.Request) -> Response:
        cache.invalidate()  # an admin write lands while the old answer is on its way
        return Response(200, json={"goal": None})

    route = respx.get(GOAL_URL).mock(side_effect=during_read)
    assert await cache.get() == {"goal": None}
    route.mock(return_value=Response(200, json={"goal": GOAL}))
    assert await cache.get() == {"goal": GOAL}


# --- goal_contribution on a new log ---


def _log(impact: dict | None, day: str = "2026-12-23") -> dict:
    return {"id": str(uuid.uuid4()), "user_id": str(uuid.uuid4()), "activity_id": str(uuid.uuid4()),
            "earned_points": 5, "impact": impact, "proof_url": None, "notes": None, "attributes": None,
            "created_at": f"{day}T10:00:00Z", "today": {"day": day, "logs": 1, "impact": impact or {}}}


async def _post_log(client, logged: dict) -> dict:
    respx.post(f"{ACTIVITY}/activities/log").mock(return_value=Response(201, json=logged))
    respx.get(f"{LEADERBOARD}/community/activities/{logged['activity_id']}").mock(return_value=Response(500))
    response = await client.post("/v1/activities/log", json={"activity_id": logged["activity_id"]}, headers=BEARER)
    assert response.status_code == 201
    return response.json()


@pytest.mark.asyncio
@respx.mock
async def test_contribution_with_a_warm_cache_makes_no_call(client, spec):
    goal = respx.get(GOAL_URL).mock(return_value=Response(200, json={"goal": GOAL}))
    await client.get("/v1/community/goal")

    body = await _post_log(client, _log({"co2_kg": 2.52, "trees": 1}))

    assert body["goal_contribution"] == {"goal_id": GOAL_ID, "metric": "co2_kg", "amount": 2.52}
    assert goal.call_count == 1
    _assert_valid(spec, _response_schema(spec, "/v1/activities/log", "post", 201), body)


@pytest.mark.asyncio
@respx.mock
async def test_contribution_with_a_cold_cache_fetches_once(client):
    goal = respx.get(GOAL_URL).mock(return_value=Response(200, json={"goal": GOAL}))

    first = await _post_log(client, _log({"co2_kg": 1.0}))
    second = await _post_log(client, _log({"co2_kg": 2.0}))

    assert (first["goal_contribution"]["amount"], second["goal_contribution"]["amount"]) == (1.0, 2.0)
    assert goal.call_count == 1  # the first fetch filled the cache


@pytest.mark.asyncio
@respx.mock
async def test_contribution_is_null_when_the_goal_is_too_slow(client, monkeypatch):
    monkeypatch.setattr(ConfigMapper.get(), "GOAL_CONTRIBUTION_TIMEOUT_SECONDS", 0.1)

    async def slow(_request: httpx.Request) -> Response:
        await asyncio.sleep(5)
        return Response(200, json={"goal": GOAL})

    respx.get(GOAL_URL).mock(side_effect=slow)
    started = time.monotonic()

    body = await _post_log(client, _log({"co2_kg": 1.0}))

    assert body["goal_contribution"] is None
    assert time.monotonic() - started < 2


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("failure", [Response(500), Response(200, text="nope"), httpx.ConnectError("down")])
async def test_contribution_is_null_when_the_goal_is_unavailable(client, failure):
    route = respx.get(GOAL_URL)
    route.mock(side_effect=failure) if isinstance(failure, Exception) else route.mock(return_value=failure)

    body = await _post_log(client, _log({"co2_kg": 1.0}))

    assert body["goal_contribution"] is None


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("goal, impact, expected", [
    (None, {"co2_kg": 1.0}, None),  # no goal
    ({**GOAL, "ends_on": "2026-12-20", "state": "ended"}, {"co2_kg": 1.0}, None),  # ended, still on show
    ({**GOAL, "starts_on": "2026-12-24"}, {"co2_kg": 1.0}, None),  # not started
    (GOAL, {"trees": 1}, 0.0),  # the log has nothing in the goal's metric
    (GOAL, None, 0.0),  # an activity without impact
    ({**GOAL, "metric": "trees"}, {"trees": 1}, 1.0),
    ({"id": "not-a-uuid"}, {"co2_kg": 1.0}, None),  # an answer we don't understand
])
async def test_contribution_follows_the_goal(client, goal, impact, expected):
    respx.get(GOAL_URL).mock(return_value=Response(200, json={"goal": goal}))

    contribution = (await _post_log(client, _log(impact)))["goal_contribution"]

    assert (contribution if contribution is None else contribution["amount"]) == expected


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("today", [None, {"day": "yesterday"}, {"logs": 1}])
async def test_contribution_is_null_without_the_logs_day(client, today):
    respx.get(GOAL_URL).mock(return_value=Response(200, json={"goal": GOAL}))

    body = await _post_log(client, {**_log({"co2_kg": 1.0}), "today": today})

    assert body["goal_contribution"] is None


def test_goal_metric_enum_matches_the_shared_one(spec):
    from eco_common.enums import ImpactMetric  # pylint: disable=import-outside-toplevel

    schemas = spec["components"]["schemas"]
    assert schemas["ImpactMetric"]["enum"] == [m.value for m in ImpactMetric]
    assert schemas["CommunityGoalCreate"]["additionalProperties"] is False
    assert schemas["CommunityGoalCreate"]["required"] == ["title", "metric", "target", "starts_on", "ends_on"]
    assert "required" not in schemas["CommunityGoalUpdate"]
