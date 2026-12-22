"""HTTP award path to leaderboard-service (used when RabbitMQ is not configured)."""

import json

import httpx
import pytest
import respx
from fastapi import HTTPException

from app.services.leaderboard_client import LeaderboardServiceClient

UPDATE_URL = "http://leaderboard-service/internal/leaderboard/update"
AWARD = {
    "event_id": "11111111-1111-4111-8111-111111111111",
    "user_id": "22222222-2222-4222-8222-222222222222",
    "points": 25,
    "occurred_at": "2026-12-01T10:00:00+00:00",
}


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [200, 201])
async def test_award_posts_to_internal_endpoint_with_secret(status_code):
    with respx.mock(assert_all_called=True) as router:
        route = router.post(UPDATE_URL).mock(return_value=httpx.Response(status_code))
        await LeaderboardServiceClient().award_points(**AWARD)

    request = route.calls.last.request
    assert request.headers["X-Internal-Secret"] == "test-secret"
    body = json.loads(request.content)
    assert body["event_id"] == AWARD["event_id"]
    assert body["points"] == 25


@pytest.mark.asyncio
async def test_rejected_award_raises_bad_gateway():
    with respx.mock() as router:
        router.post(UPDATE_URL).mock(return_value=httpx.Response(401))
        with pytest.raises(HTTPException) as exc:
            await LeaderboardServiceClient().award_points(**AWARD)
    assert exc.value.status_code == 502


@pytest.mark.asyncio
async def test_unreachable_leaderboard_raises_service_unavailable():
    with respx.mock() as router:
        router.post(UPDATE_URL).mock(side_effect=httpx.ConnectError("down"))
        with pytest.raises(HTTPException) as exc:
            await LeaderboardServiceClient().award_points(**AWARD)
    assert exc.value.status_code == 503
