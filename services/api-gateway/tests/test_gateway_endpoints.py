import pytest
import respx
from fastapi import status
from httpx import Response


@pytest.mark.asyncio
@respx.mock
async def test_login_proxy(client):
    respx.post("http://localhost:8000/auth/login").mock(
        return_value=Response(status_code=200, json={"access_token": "abc"})
    )

    response = await client.post("/auth/login", json={"email": "user@example.com", "password": "pwd"})
    assert response.status_code == status.HTTP_200_OK
    assert response.json()["access_token"] == "abc"


@pytest.mark.asyncio
@respx.mock
async def test_log_activity_requires_token(client):
    respx.post("http://localhost:8004/activities/log").mock(return_value=Response(status_code=201, json={"id": "1"}))

    response = await client.post("/activities/log", json={"activity_id": "1"})
    assert response.status_code == status.HTTP_401_UNAUTHORIZED

    response = await client.post(
        "/activities/log",
        headers={"Authorization": "Bearer token"},
        json={"activity_id": "1"},
    )
    assert response.status_code == status.HTTP_201_CREATED
    assert response.json()["id"] == "1"


@pytest.mark.asyncio
@respx.mock
async def test_summary_combines_services(client):
    respx.get("http://localhost:8000/auth/verify").mock(
        return_value=Response(status_code=200, json={"id": "user", "email": "user@example.com"})
    )
    respx.get("http://localhost:8004/activities/my/stats").mock(
        return_value=Response(status_code=200, json={"total_points": 42})
    )
    respx.get("http://localhost:8005/leaderboard/me").mock(
        return_value=Response(status_code=200, json={"rank_global": 10})
    )

    response = await client.get(
        "/me/summary",
        headers={"Authorization": "Bearer token"},
    )
    assert response.status_code == status.HTTP_200_OK
    payload = response.json()
    assert payload["profile"]["email"] == "user@example.com"
    assert payload["activity_stats"]["total_points"] == 42
    assert payload["leaderboard"]["rank_global"] == 10
