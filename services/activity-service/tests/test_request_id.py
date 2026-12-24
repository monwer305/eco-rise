"""X-Request-ID: returned to the caller and forwarded on calls to other services."""

from __future__ import annotations

import httpx
import pytest
import respx
from httpx import AsyncClient

from app.services.leaderboard_client import LeaderboardServiceClient
from eco_common.request_id import reset_request_id, set_request_id

VERIFY_URL = "http://auth-service/auth/verify"


@pytest.mark.asyncio
async def test_responses_carry_the_request_id(client: AsyncClient) -> None:
    response = await client.get("/health", headers={"X-Request-ID": "from-gateway-1"})
    assert response.headers["X-Request-ID"] == "from-gateway-1"
    assert (await client.get("/health")).headers[
        "X-Request-ID"
    ]  # generated when absent


@pytest.mark.asyncio
async def test_the_request_id_is_forwarded_to_auth(client: AsyncClient) -> None:
    with respx.mock(assert_all_called=True) as router:
        route = router.get(VERIFY_URL).mock(return_value=httpx.Response(401))
        response = await client.get(
            "/activities/my/stats",
            headers={"Authorization": "Bearer some-token", "X-Request-ID": "follow-me"},
        )
    assert response.status_code == 401
    assert route.calls.last.request.headers["X-Request-ID"] == "follow-me"


@pytest.mark.asyncio
async def test_the_leaderboard_fallback_forwards_it_only_inside_a_request() -> None:
    award = {
        "event_id": "e1",
        "user_id": "u1",
        "points": 1,
        "occurred_at": "2026-12-01T10:00:00+00:00",
    }
    with respx.mock(assert_all_called=True) as router:
        route = router.post(
            "http://leaderboard-service/internal/leaderboard/update"
        ).mock(return_value=httpx.Response(201))
        await LeaderboardServiceClient().award_points(**award)
        assert (
            "X-Request-ID" not in route.calls.last.request.headers
        )  # outbox worker: no request
        token = set_request_id("req-7")
        try:
            await LeaderboardServiceClient().award_points(**award)
        finally:
            reset_request_id(token)
    assert route.calls.last.request.headers["X-Request-ID"] == "req-7"
