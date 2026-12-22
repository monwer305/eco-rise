import json
import uuid

import httpx
import pytest
import respx
from fastapi import status
from httpx import Response

from tests.conftest import ACTIVITY, AUTH, LEADERBOARD

BEARER = {"Authorization": "Bearer token-abc"}


# --- pass-through basics ---


@pytest.mark.asyncio
@respx.mock
async def test_login_forwards_body_and_returns_downstream_response(client):
    route = respx.post(f"{AUTH}/auth/login").mock(
        return_value=Response(200, json={"access_token": "abc", "token_type": "bearer"})
    )
    body = {"email": "user@example.com", "password": "pwd"}
    response = await client.post("/auth/login", json=body)

    assert response.status_code == 200
    assert response.json()["access_token"] == "abc"
    assert json.loads(route.calls.last.request.content) == body


@pytest.mark.asyncio
@respx.mock
async def test_register_accepts_non_string_fields(client):
    """Regression: the old route parsed the body as dict[str, str] and rejected anything else."""
    route = respx.post(f"{AUTH}/auth/register").mock(return_value=Response(201, json={"id": "u1"}))
    body = {"email": "a@example.com", "password": "pwd", "display_name": None, "accept_terms": True}

    response = await client.post("/auth/register", json=body)

    assert response.status_code == 201
    assert json.loads(route.calls.last.request.content) == body


@pytest.mark.asyncio
@respx.mock
async def test_rate_limit_keeps_retry_after_header(client):
    respx.post(f"{AUTH}/auth/login").mock(
        return_value=Response(429, json={"detail": "Too many attempts"}, headers={"Retry-After": "42"})
    )
    response = await client.post("/auth/login", json={})

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "42"
    assert response.json() == {"detail": "Too many attempts"}


@pytest.mark.asyncio
@respx.mock
async def test_query_parameters_are_forwarded(client):
    route = respx.get(f"{LEADERBOARD}/leaderboard/global").mock(return_value=Response(200, json={"results": []}))

    response = await client.get("/leaderboard/global", params={"limit": 5, "offset": 10})

    assert response.status_code == 200
    assert dict(route.calls.last.request.url.params) == {"limit": "5", "offset": "10"}


@pytest.mark.asyncio
@respx.mock
async def test_delete_returns_downstream_204(client):
    activity_id = uuid.uuid4()
    respx.delete(f"{ACTIVITY}/activities/{activity_id}").mock(return_value=Response(204))

    response = await client.delete(f"/activities/{activity_id}", headers=BEARER)

    assert response.status_code == 204
    assert response.content == b""


# --- headers sent downstream ---


@pytest.mark.asyncio
@respx.mock
async def test_downstream_headers(client):
    route = respx.get(f"{AUTH}/users/me").mock(return_value=Response(200, json={"id": "u1"}))

    response = await client.get(
        "/users/me",
        headers={**BEARER, "X-Forwarded-For": "6.6.6.6", "Cookie": "session=secret", "X-Request-ID": "req-123"},
    )

    sent = route.calls.last.request.headers
    assert sent["authorization"] == "Bearer token-abc"
    # The caller's address as the gateway saw it, never the client-supplied header.
    assert sent["x-forwarded-for"] == "203.0.113.7"
    assert "cookie" not in sent
    assert sent["x-request-id"] == "req-123"
    assert response.headers["X-Request-ID"] == "req-123"


@pytest.mark.asyncio
@respx.mock
async def test_request_id_generated_when_missing_or_unsafe(client):
    route = respx.get(f"{ACTIVITY}/activities/").mock(return_value=Response(200, json=[]))

    response = await client.get("/activities/", headers={"X-Request-ID": "bad id\nwith newline"})

    generated = response.headers["X-Request-ID"]
    assert generated != "bad id\nwith newline" and len(generated) == 32
    assert route.calls.last.request.headers["x-request-id"] == generated


# --- what the gateway refuses ---


@pytest.mark.asyncio
@respx.mock
async def test_authenticated_routes_reject_missing_token_without_calling_downstream(client):
    route = respx.post(f"{ACTIVITY}/activities/log").mock(return_value=Response(201, json={"id": "1"}))

    for headers in ({}, {"Authorization": "Basic abc"}, {"Authorization": "Bearer "}):
        response = await client.post("/activities/log", json={"activity_id": "1"}, headers=headers)
        assert response.status_code == 401
        assert response.json() == {"detail": "Not authenticated"}
    assert not route.called

    response = await client.post("/activities/log", json={"activity_id": "1"}, headers=BEARER)
    assert response.status_code == 201


@pytest.mark.asyncio
@respx.mock
async def test_path_ids_must_be_uuids(client):
    """Only declared paths are reachable: a crafted id can't steer the request elsewhere."""
    for path in ("/activities/not-a-uuid", "/activities/..%2F..%2Finternal"):
        response = await client.get(path)
        assert response.status_code in (404, 422)
    assert not respx.calls.called


@pytest.mark.asyncio
@respx.mock
async def test_fixed_paths_win_over_activity_id(client):
    route = respx.get(f"{ACTIVITY}/activities/my").mock(return_value=Response(200, json=[]))
    response = await client.get("/activities/my", headers=BEARER)
    assert response.status_code == 200 and route.called


@pytest.mark.asyncio
async def test_internal_endpoints_are_not_exposed(client):
    response = await client.post("/internal/leaderboard/update", json={})
    assert response.status_code == 404


# --- error mapping ---


@pytest.mark.asyncio
@respx.mock
async def test_downstream_client_errors_pass_through_unwrapped(client):
    """Regression: the downstream JSON body used to be re-wrapped as a string detail."""
    respx.post(f"{ACTIVITY}/activities/log").mock(
        return_value=Response(429, json={"detail": "Rate limit exceeded. Please try again later."})
    )
    response = await client.post("/activities/log", headers=BEARER, json={})
    assert response.status_code == 429
    assert response.json() == {"detail": "Rate limit exceeded. Please try again later."}


@pytest.mark.asyncio
@respx.mock
async def test_downstream_failures_do_not_leak_internals(client):
    url = f"{ACTIVITY}/activities/log"

    respx.post(url).mock(return_value=Response(500, text="Traceback ..."))
    response = await client.post("/activities/log", headers=BEARER, json={})
    assert (response.status_code, response.json()) == (502, {"detail": "Upstream service error"})

    respx.post(url).mock(side_effect=httpx.ConnectError("refused"))
    response = await client.post("/activities/log", headers=BEARER, json={})
    assert (response.status_code, response.json()) == (503, {"detail": "Upstream service unavailable"})

    respx.post(url).mock(side_effect=httpx.ReadTimeout("slow"))
    response = await client.post("/activities/log", headers=BEARER, json={})
    assert (response.status_code, response.json()) == (504, {"detail": "Upstream service timed out"})
    assert "localhost" not in response.text


# --- /me/summary ---


def _mock_summary(stats=None, rank=None, profile=None):
    respx.get(f"{AUTH}/auth/verify").mock(
        return_value=profile or Response(200, json={"id": "user", "email": "user@example.com"})
    )
    respx.get(f"{ACTIVITY}/activities/my/stats").mock(return_value=stats or Response(200, json={"total_points": 42}))
    respx.get(f"{LEADERBOARD}/leaderboard/me").mock(return_value=rank or Response(200, json={"rank_global": 10}))


@pytest.mark.asyncio
@respx.mock
async def test_summary_combines_services(client):
    _mock_summary()
    response = await client.get("/me/summary", headers=BEARER)

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {
        "profile": {"id": "user", "email": "user@example.com"},
        "activity_stats": {"total_points": 42},
        "leaderboard": {"rank_global": 10},
        "unavailable": [],
    }


@pytest.mark.asyncio
@respx.mock
async def test_summary_degrades_when_a_part_fails(client):
    _mock_summary(rank=Response(500))
    response = await client.get("/me/summary", headers=BEARER)

    assert response.status_code == 200
    body = response.json()
    assert body["leaderboard"] is None and body["unavailable"] == ["leaderboard"]
    assert body["activity_stats"] == {"total_points": 42}


@pytest.mark.asyncio
@respx.mock
async def test_summary_user_without_rank_is_not_an_error(client):
    _mock_summary(rank=Response(404, json={"detail": "not found"}))
    body = (await client.get("/me/summary", headers=BEARER)).json()
    assert body["leaderboard"] is None and body["unavailable"] == []


@pytest.mark.asyncio
@respx.mock
async def test_summary_bad_token_is_401(client):
    _mock_summary(profile=Response(401, json={"detail": "Invalid credentials"}))
    response = await client.get("/me/summary", headers=BEARER)
    assert response.status_code == 401


# --- health ---


@pytest.mark.asyncio
@respx.mock
async def test_readiness_reports_each_service(client):
    respx.get(f"{AUTH}/status").mock(return_value=Response(200))
    respx.get(f"{ACTIVITY}/health").mock(return_value=Response(200))
    leaderboard = respx.get(f"{LEADERBOARD}/health").mock(return_value=Response(200))

    response = await client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "services": {"auth": "ok", "activity": "ok", "leaderboard": "ok"}}

    leaderboard.mock(side_effect=httpx.ConnectError("down"))
    response = await client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["services"]["leaderboard"] == "unavailable"


@pytest.mark.asyncio
async def test_liveness_needs_no_downstream(client):
    response = await client.get("/health")
    assert response.status_code == 200


# --- connection reuse and CORS ---


@pytest.mark.asyncio
@respx.mock
async def test_downstream_connection_pool_is_reused(client):
    from app.services.registry import get_activity_client

    respx.get(f"{ACTIVITY}/activities/").mock(return_value=Response(200, json=[]))
    await client.get("/activities/")
    first = get_activity_client()._http()  # pylint: disable=protected-access
    await client.get("/activities/")
    assert get_activity_client()._http() is first  # pylint: disable=protected-access


@pytest.mark.asyncio
async def test_cors_disabled_by_default(client):
    response = await client.options(
        "/auth/login", headers={"Origin": "http://evil.test", "Access-Control-Request-Method": "POST"}
    )
    assert "access-control-allow-origin" not in response.headers


@pytest.mark.asyncio
async def test_cors_allows_configured_origin(monkeypatch):
    from app.main import create_app

    monkeypatch.setenv("CORS_ALLOW_ORIGINS", "http://localhost:3000")
    application = create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application), base_url="http://gw") as c:
        allowed = await c.options(
            "/auth/login", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"}
        )
        denied = await c.options(
            "/auth/login", headers={"Origin": "http://evil.test", "Access-Control-Request-Method": "POST"}
        )
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "access-control-allow-origin" not in denied.headers
    monkeypatch.delenv("CORS_ALLOW_ORIGINS")
    create_app()  # restore settings for later tests
