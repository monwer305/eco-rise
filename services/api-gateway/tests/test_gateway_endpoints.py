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
    response = await client.post("/v1/auth/login", json=body)

    assert response.status_code == 200
    assert response.json()["access_token"] == "abc"
    assert json.loads(route.calls.last.request.content) == body


@pytest.mark.asyncio
@respx.mock
async def test_register_accepts_non_string_fields(client):
    """Regression: the old route parsed the body as dict[str, str] and rejected anything else."""
    route = respx.post(f"{AUTH}/auth/register").mock(return_value=Response(201, json={"id": "u1"}))
    body = {"email": "a@example.com", "password": "pwd", "display_name": None, "accept_terms": True}

    response = await client.post("/v1/auth/register", json=body)

    assert response.status_code == 201
    assert json.loads(route.calls.last.request.content) == body


@pytest.mark.asyncio
@respx.mock
async def test_rate_limit_keeps_retry_after_header(client):
    respx.post(f"{AUTH}/auth/login").mock(
        return_value=Response(429, json={"detail": "Too many attempts"}, headers={"Retry-After": "42"})
    )
    response = await client.post("/v1/auth/login", json={})

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "42"
    assert response.json() == {"detail": "Too many attempts"}


@pytest.mark.asyncio
@respx.mock
async def test_query_parameters_are_forwarded(client):
    route = respx.get(f"{LEADERBOARD}/leaderboard/global").mock(return_value=Response(200, json={"results": []}))

    response = await client.get("/v1/leaderboard/global", params={"limit": 5, "offset": 10})

    assert response.status_code == 200
    assert dict(route.calls.last.request.url.params) == {"limit": "5", "offset": "10"}


@pytest.mark.asyncio
@respx.mock
async def test_delete_returns_downstream_204(client):
    activity_id = uuid.uuid4()
    respx.delete(f"{ACTIVITY}/activities/{activity_id}").mock(return_value=Response(204))

    response = await client.delete(f"/v1/activities/{activity_id}", headers=BEARER)

    assert response.status_code == 204
    assert response.content == b""


# --- headers sent downstream ---


@pytest.mark.asyncio
@respx.mock
async def test_downstream_headers(client):
    route = respx.get(f"{AUTH}/users/me").mock(return_value=Response(200, json={"id": "u1"}))

    response = await client.get(
        "/v1/users/me",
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

    response = await client.get("/v1/activities/", headers={"X-Request-ID": "bad id\nwith newline"})

    generated = response.headers["X-Request-ID"]
    assert generated != "bad id\nwith newline" and len(generated) == 32
    assert route.calls.last.request.headers["x-request-id"] == generated


# --- what the gateway refuses ---


@pytest.mark.asyncio
@respx.mock
async def test_authenticated_routes_reject_missing_token_without_calling_downstream(client):
    route = respx.post(f"{ACTIVITY}/activities/log").mock(return_value=Response(201, json={"id": "1"}))

    for headers in ({}, {"Authorization": "Basic abc"}, {"Authorization": "Bearer "}):
        response = await client.post("/v1/activities/log", json={"activity_id": "1"}, headers=headers)
        assert response.status_code == 401
        assert response.json() == {"error": {"code": "unauthorized", "message": "Not authenticated"}}
    assert not route.called

    response = await client.post("/v1/activities/log", json={"activity_id": "1"}, headers=BEARER)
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
    response = await client.get("/v1/activities/my", headers=BEARER)
    assert response.status_code == 200 and route.called


@pytest.mark.asyncio
async def test_internal_endpoints_are_not_exposed(client):
    response = await client.post("/v1/internal/leaderboard/update", json={})
    assert response.status_code == 404


# --- error mapping ---


@pytest.mark.asyncio
@respx.mock
async def test_downstream_client_errors_pass_through_unwrapped(client):
    """4xx bodies (already in the shared error format) reach the client unchanged."""
    body = {"error": {"code": "rate_limited", "message": "Rate limit exceeded. Please try again later."}}
    respx.post(f"{ACTIVITY}/activities/log").mock(return_value=Response(429, json=body))
    response = await client.post("/v1/activities/log", headers=BEARER, json={})
    assert response.status_code == 429
    assert response.json() == body


@pytest.mark.parametrize(
    "downstream, expected",
    [
        ({"error": {"code": "not_found", "message": "Nope"}}, {"error": {"code": "not_found", "message": "Nope"}}),
        ({"detail": "Old style"}, {"error": {"code": "not_found", "message": "Old style"}}),
    ],
)
def test_upstream_error_keeps_or_converts_the_body(downstream, expected):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.services.http_client import upstream_error
    from eco_common.errors import install_error_handlers

    app = FastAPI()
    install_error_handlers(app)

    @app.get("/x")
    def x():
        raise upstream_error(Response(404, json=downstream, request=httpx.Request("GET", "http://svc/x")))

    assert TestClient(app).get("/x").json() == expected


@pytest.mark.asyncio
@respx.mock
async def test_downstream_failures_do_not_leak_internals(client):
    url = f"{ACTIVITY}/activities/log"

    respx.post(url).mock(return_value=Response(500, text="Traceback ..."))
    response = await client.post("/v1/activities/log", headers=BEARER, json={})
    assert (response.status_code, response.json()) == (502, {"error": {"code": "bad_gateway", "message": "Upstream service error"}})

    respx.post(url).mock(side_effect=httpx.ConnectError("refused"))
    response = await client.post("/v1/activities/log", headers=BEARER, json={})
    assert (response.status_code, response.json()) == (503, {"error": {"code": "service_unavailable", "message": "Upstream service unavailable"}})

    respx.post(url).mock(side_effect=httpx.ReadTimeout("slow"))
    response = await client.post("/v1/activities/log", headers=BEARER, json={})
    assert (response.status_code, response.json()) == (504, {"error": {"code": "gateway_timeout", "message": "Upstream service timed out"}})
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
    response = await client.get("/v1/me/summary", headers=BEARER)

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
    response = await client.get("/v1/me/summary", headers=BEARER)

    assert response.status_code == 200
    body = response.json()
    assert body["leaderboard"] is None and body["unavailable"] == ["leaderboard"]
    assert body["activity_stats"] == {"total_points": 42}


@pytest.mark.asyncio
@respx.mock
async def test_summary_user_without_rank_is_not_an_error(client):
    _mock_summary(rank=Response(404, json={"detail": "not found"}))
    body = (await client.get("/v1/me/summary", headers=BEARER)).json()
    assert body["leaderboard"] is None and body["unavailable"] == []


@pytest.mark.asyncio
@respx.mock
async def test_summary_bad_token_is_401(client):
    _mock_summary(profile=Response(401, json={"detail": "Invalid credentials"}))
    response = await client.get("/v1/me/summary", headers=BEARER)
    assert response.status_code == 401


# --- health ---


@pytest.mark.asyncio
@respx.mock
async def test_readiness_reports_each_service(client):
    respx.get(f"{AUTH}/health/ready").mock(return_value=Response(200))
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
@respx.mock
async def test_readiness_uses_auth_readiness_and_its_database_check(client):
    # auth's /health/ready answers 503 when its database is down; the gateway is then degraded.
    auth = respx.get(f"{AUTH}/health/ready").mock(
        return_value=Response(503, json={"status": "degraded", "checks": {"database": "unavailable"}})
    )
    deprecated = respx.get(f"{AUTH}/status").mock(return_value=Response(200))
    respx.get(f"{ACTIVITY}/health").mock(return_value=Response(200))
    respx.get(f"{LEADERBOARD}/health").mock(return_value=Response(200))

    response = await client.get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "services": {"auth": "unavailable", "activity": "ok", "leaderboard": "ok"}}
    assert auth.called and not deprecated.called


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
    await client.get("/v1/activities/")
    first = get_activity_client()._http()  # pylint: disable=protected-access
    await client.get("/v1/activities/")
    assert get_activity_client()._http() is first  # pylint: disable=protected-access


@pytest.mark.asyncio
async def test_cors_disabled_by_default(client):
    response = await client.options(
        "/v1/auth/login", headers={"Origin": "http://evil.test", "Access-Control-Request-Method": "POST"}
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


@pytest.mark.asyncio
@respx.mock
async def test_cors_lets_browser_apps_retry_logs_safely(monkeypatch):
    from app.main import create_app

    respx.post(f"{ACTIVITY}/activities/log").mock(
        return_value=Response(201, json={"id": "x"}, headers={"Idempotent-Replayed": "true"})
    )
    monkeypatch.setenv("CORS_ALLOW_ORIGINS", "http://localhost:3000")
    application = create_app()
    origin = {"Origin": "http://localhost:3000"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application), base_url="http://gw") as c:
        preflight = await c.options(
            "/v1/activities/log",
            headers={**origin, "Access-Control-Request-Method": "POST",
                     "Access-Control-Request-Headers": "authorization, content-type, idempotency-key"},
        )
        logged = await c.post(
            "/v1/activities/log", headers={**origin, **BEARER, "Idempotency-Key": "k1"}, json={"activity_id": "x"}
        )
    assert preflight.status_code == 200
    assert "idempotency-key" in preflight.headers["access-control-allow-headers"].lower()
    exposed = logged.headers["access-control-expose-headers"].lower()
    for header in ("idempotent-replayed", "retry-after", "x-request-id", "content-disposition"):
        assert header in exposed
    monkeypatch.delenv("CORS_ALLOW_ORIGINS")
    create_app()  # restore settings for later tests


# --- versioning ---


@pytest.mark.asyncio
@respx.mock
async def test_api_is_versioned_and_health_is_not(client):
    respx.get(f"{ACTIVITY}/activities/").mock(return_value=Response(200, json={"items": [], "total": 0, "limit": 50, "offset": 0}))
    assert (await client.get("/v1/activities/")).status_code == 200
    old = await client.get("/activities/")
    assert old.status_code == 404 and old.json()["error"]["code"] == "not_found"
    assert (await client.get("/health")).status_code == 200
    assert (await client.get("/v1/health")).status_code == 404


def test_openapi_contract_is_up_to_date():
    """openapi.json is the committed API contract; regenerate it with `make openapi`."""
    import importlib.util
    from pathlib import Path

    script = Path(__file__).resolve().parent.parent / "scripts" / "openapi.py"
    spec = importlib.util.spec_from_file_location("openapi_script", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.SPEC_PATH.read_text() == module.render(), "openapi.json is out of date: run `make openapi`"


# --- "you're not alone": community counters ---


@pytest.mark.asyncio
@respx.mock
async def test_logging_returns_who_else_did_it_today(client):
    activity_id = str(uuid.uuid4())
    submission = {"id": str(uuid.uuid4()), "activity_id": activity_id, "earned_points": 5}
    respx.post(f"{ACTIVITY}/activities/log").mock(return_value=Response(201, json=submission))
    together = {"activity_id": activity_id, "period": "today", "people": 214, "others": 213, "logs": 230,
                "impact": {"co2_kg": 512.4}, "since": "2026-12-22"}
    community = respx.get(f"{LEADERBOARD}/community/activities/{activity_id}").mock(
        return_value=Response(200, json=together)
    )
    respx.get(f"{LEADERBOARD}/community/goal").mock(return_value=Response(200, json={"goal": None}))

    response = await client.post("/v1/activities/log", json={"activity_id": activity_id}, headers=BEARER)

    assert response.status_code == 201
    # Without the pieces to combine (an older activity- or community-service), as they came
    assert response.json() == {
        **submission, "together": {**together, "includes_this_log": False}, "goal_contribution": None
    }
    sent = community.calls.last.request
    assert sent.url.params["period"] == "today"
    assert sent.headers["authorization"] == BEARER["Authorization"]  # so "others" leaves the caller out


def _logged(activity_id: str, logs: int, impact: dict, day: str = "2026-12-23") -> dict:
    return {"id": str(uuid.uuid4()), "activity_id": activity_id, "earned_points": 5,
            "today": {"day": day, "logs": logs, "impact": impact}}


def _counters(activity_id: str, *, people: int, logs: int, impact: dict, others: int, others_logs: int,
              others_impact: dict, since: str = "2026-12-23") -> dict:
    return {"activity_id": activity_id, "period": "today", "since": since, "people": people, "logs": logs,
            "impact": impact, "cheers": 3, "cheered": False, "others": others, "others_logs": others_logs,
            "others_impact": others_impact, "amounts_shown": True}


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("arrived", [False, True], ids=["event-not-consumed-yet", "event-consumed"])
async def test_together_includes_this_log_whether_or_not_the_leaderboard_has_it(client, arrived):
    activity_id = str(uuid.uuid4())
    respx.post(f"{ACTIVITY}/activities/log").mock(return_value=Response(201, json=_logged(activity_id, 1, {"co2_kg": 2.1})))
    # Two other people, 3 logs, 7.35 kg; with my event in, the raw totals would be 3 people.
    raw = dict(people=3, logs=4, impact={"co2_kg": 9.45}) if arrived else dict(people=2, logs=3, impact={"co2_kg": 7.35})
    respx.get(f"{LEADERBOARD}/community/activities/{activity_id}").mock(return_value=Response(200, json=_counters(
        activity_id, **raw, others=2, others_logs=3, others_impact={"co2_kg": 7.35})))

    together = (await client.post("/v1/activities/log", json={"activity_id": activity_id}, headers=BEARER)).json()["together"]

    assert together["includes_this_log"] is True
    assert (together["people"], together["others"], together["logs"]) == (3, 2, 4)
    assert together["impact"] == {"co2_kg": 9.45}
    assert (together["others_logs"], together["others_impact"]) == (3, {"co2_kg": 7.35})
    assert together["cheers"] == 3 and together["cheered"] is False


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("arrived", [0, 1, 2], ids=["none-consumed", "first-consumed", "both-consumed"])
async def test_a_second_log_the_same_day_counts_me_once(client, arrived):
    activity_id = str(uuid.uuid4())
    respx.post(f"{ACTIVITY}/activities/log").mock(
        return_value=Response(201, json=_logged(activity_id, 2, {"co2_kg": 3.15, "trees": 1}))
    )
    mine = [0.0, 2.1, 3.15][arrived]
    respx.get(f"{LEADERBOARD}/community/activities/{activity_id}").mock(return_value=Response(200, json=_counters(
        activity_id, people=3 + (arrived > 0), logs=3 + arrived, impact={"co2_kg": round(4.2 + mine, 3)},
        others=3, others_logs=3, others_impact={"co2_kg": 4.2})))

    together = (await client.post("/v1/activities/log", json={"activity_id": activity_id}, headers=BEARER)).json()["together"]

    assert together["includes_this_log"] is True
    assert (together["people"], together["others"], together["logs"]) == (4, 3, 5)
    # The trees aren't in the leaderboard's impact: too few people planted any, so my own doesn't show there
    assert together["impact"] == {"co2_kg": 7.35}


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("others", [0, 1, 2])
@pytest.mark.parametrize("arrived", [False, True])
@pytest.mark.parametrize("flag", [{"amounts_shown": False}, {}], ids=["hidden", "older-service"])
async def test_my_own_log_never_makes_hidden_amounts_appear(client, others, arrived, flag):
    activity_id = str(uuid.uuid4())
    respx.post(f"{ACTIVITY}/activities/log").mock(
        return_value=Response(201, json=_logged(activity_id, 2, {"co2_kg": 2.1})))
    people = others + arrived
    raw = _counters(activity_id, people=people, logs=people, impact={}, others=others, others_logs=None, others_impact=None)
    del raw["amounts_shown"]
    respx.get(f"{LEADERBOARD}/community/activities/{activity_id}").mock(return_value=Response(200, json={**raw, **flag}))

    together = (await client.post("/v1/activities/log", json={"activity_id": activity_id}, headers=BEARER)).json()["together"]

    assert together == {**raw, "people": others + 1, "logs": others + 1, "impact": {}, "amounts_shown": False,
                        "includes_this_log": True}


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize(
    "today, counters",
    [
        ({"day": "2026-12-23", "logs": 1, "impact": {}}, {"since": "2026-12-24"}),  # across UTC midnight
        ({"day": "2026-12-23", "logs": 0, "impact": {}}, {}),
        ({"day": "2026-12-23", "logs": "1", "impact": {}}, {}),
        ({"day": "2026-12-23", "logs": 1, "impact": {"co2_kg": "2"}}, {}),
        (None, {}),
        ({"day": "2026-12-23", "logs": 1, "impact": {}}, {"others_logs": None}),
        ({"day": "2026-12-23", "logs": 1, "impact": {}}, {"others_impact": [1]}),
        ({"day": "2026-12-23", "logs": 1, "impact": {}}, {"others": True}),
    ],
)
async def test_counters_that_cant_be_combined_come_as_they_are(client, today, counters):
    activity_id = str(uuid.uuid4())
    respx.post(f"{ACTIVITY}/activities/log").mock(return_value=Response(201, json={
        "id": str(uuid.uuid4()), "activity_id": activity_id, "today": today}))
    raw = {**_counters(activity_id, people=2, logs=3, impact={"co2_kg": 1}, others=2, others_logs=3,
                       others_impact={"co2_kg": 1}), **counters}
    respx.get(f"{LEADERBOARD}/community/activities/{activity_id}").mock(return_value=Response(200, json=raw))

    response = await client.post("/v1/activities/log", json={"activity_id": activity_id}, headers=BEARER)

    assert response.status_code == 201
    assert response.json()["together"] == {**raw, "includes_this_log": False}


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize(
    "failure",
    [Response(500, json={}), Response(404, json={}), httpx.ConnectError("down"), httpx.ReadTimeout("slow")],
)
async def test_logging_succeeds_when_the_counters_are_unavailable(client, failure):
    activity_id = str(uuid.uuid4())
    submission = {"id": str(uuid.uuid4()), "activity_id": activity_id}
    respx.post(f"{ACTIVITY}/activities/log").mock(return_value=Response(201, json=submission))
    for route in (respx.get(f"{LEADERBOARD}/community/activities/{activity_id}"), respx.get(f"{LEADERBOARD}/community/goal")):
        if isinstance(failure, Exception):
            route.mock(side_effect=failure)
        else:
            route.mock(return_value=failure)

    response = await client.post("/v1/activities/log", json={"activity_id": activity_id}, headers=BEARER)

    assert response.status_code == 201
    assert response.json() == {**submission, "together": None, "goal_contribution": None}


@pytest.mark.asyncio
@respx.mock
async def test_idempotency_key_goes_down_and_replay_flag_comes_back(client):
    activity_id = str(uuid.uuid4())
    submission = {"id": str(uuid.uuid4()), "activity_id": activity_id}
    log_route = respx.post(f"{ACTIVITY}/activities/log").mock(
        return_value=Response(201, json=submission, headers={"Idempotent-Replayed": "true"})
    )
    respx.get(f"{LEADERBOARD}/community/activities/{activity_id}").mock(return_value=Response(200, json={}))

    response = await client.post(
        "/v1/activities/log", json={"activity_id": activity_id}, headers={**BEARER, "Idempotency-Key": "abc-123"}
    )

    assert response.status_code == 201
    assert log_route.calls.last.request.headers["idempotency-key"] == "abc-123"
    assert response.headers["idempotent-replayed"] == "true"


@pytest.mark.asyncio
@respx.mock
async def test_a_limit_refusal_keeps_its_code_and_retry_after(client):
    body = {"error": {"code": "daily_limit_reached", "message": "You've logged this once today."}}
    respx.post(f"{ACTIVITY}/activities/log").mock(
        return_value=Response(429, json=body, headers={"Retry-After": "3600"})
    )

    response = await client.post("/v1/activities/log", json={"activity_id": str(uuid.uuid4())}, headers=BEARER)

    assert response.status_code == 429 and response.json() == body
    assert response.headers["retry-after"] == "3600"


@pytest.mark.asyncio
@respx.mock
async def test_a_failed_log_is_passed_through_without_counters(client):
    body = {"error": {"code": "not_found", "message": "Activity not found"}}
    respx.post(f"{ACTIVITY}/activities/log").mock(return_value=Response(404, json=body))
    community = respx.get(url__startswith=f"{LEADERBOARD}/community/")

    response = await client.post("/v1/activities/log", json={"activity_id": str(uuid.uuid4())}, headers=BEARER)

    assert response.status_code == 404 and response.json() == body
    assert not community.called


@pytest.mark.asyncio
@respx.mock
async def test_community_routes_are_public_and_forward_params_and_token(client):
    activity_id = str(uuid.uuid4())
    impact = respx.get(f"{LEADERBOARD}/community/impact").mock(return_value=Response(200, json={"people": 3}))
    listing = respx.get(f"{LEADERBOARD}/community/activities").mock(return_value=Response(200, json={"items": []}))
    one = respx.get(f"{LEADERBOARD}/community/activities/{activity_id}").mock(
        return_value=Response(200, json={"people": 1})
    )

    assert (await client.get("/v1/community/impact", params={"period": "week"})).json() == {"people": 3}
    assert impact.calls.last.request.url.params["period"] == "week"
    assert (await client.get("/v1/community/activities", params={"limit": 5})).status_code == 200
    assert listing.calls.last.request.url.params["limit"] == "5"
    assert (await client.get(f"/v1/community/activities/{activity_id}", headers=BEARER)).status_code == 200
    assert one.calls.last.request.headers["authorization"] == BEARER["Authorization"]
    assert (await client.get("/v1/community/activities/not-a-uuid")).status_code == 422


@pytest.mark.asyncio
@respx.mock
async def test_cheers_are_forwarded_with_the_token_and_need_one(client):
    activity_id = str(uuid.uuid4())
    url = f"{LEADERBOARD}/community/activities/{activity_id}/cheers"
    post = respx.post(url).mock(return_value=Response(200, json={"cheers": 1, "cheered": True}))
    delete = respx.delete(url).mock(return_value=Response(200, json={"cheers": 0, "cheered": False}))

    assert (await client.post(f"/v1/community/activities/{activity_id}/cheers", headers=BEARER)).json()["cheers"] == 1
    assert post.calls.last.request.headers["authorization"] == BEARER["Authorization"]
    assert (await client.delete(f"/v1/community/activities/{activity_id}/cheers", headers=BEARER)).status_code == 200
    assert delete.called

    assert (await client.post(f"/v1/community/activities/{activity_id}/cheers")).status_code == 401
    assert post.call_count == 1  # rejected without calling downstream


@pytest.mark.asyncio
@respx.mock
async def test_email_verification_routes_are_public_pass_throughs(client):
    verify = respx.post(f"{AUTH}/auth/verify-email").mock(return_value=Response(200, json={"email_verified": True}))
    resend = respx.post(f"{AUTH}/auth/verify-email/resend").mock(return_value=Response(200, json={"message": "ok"}))

    assert (await client.post("/v1/auth/verify-email", json={"token": "t"})).json() == {"email_verified": True}
    assert json.loads(verify.calls.last.request.content) == {"token": "t"}
    assert (await client.post("/v1/auth/verify-email/resend", json={"email": "a@b.co"})).status_code == 200
    assert json.loads(resend.calls.last.request.content) == {"email": "a@b.co"}


# --- /me/export and account deletion ---


def _mock_export(profile=None, activities=None, community=None):
    routes = {
        "profile": respx.get(f"{AUTH}/users/me/export").mock(
            return_value=profile or Response(200, json={"id": "user", "email": "user@example.com", "audit_events": []})
        ),
        "activities": respx.get(f"{ACTIVITY}/activities/my/export").mock(
            return_value=activities or Response(200, json={"submissions": [{"notes": "biked"}], "stats": {"total_logs": 1}})
        ),
        "community": respx.get(f"{LEADERBOARD}/leaderboard/me/export").mock(
            return_value=community or Response(200, json={"score": None, "score_events": [], "counted_in": [], "cheers": []})
        ),
    }
    return routes


@pytest.mark.asyncio
@respx.mock
async def test_export_combines_every_service_into_one_file(client):
    routes = _mock_export()
    response = await client.get("/v1/me/export", headers=BEARER)

    assert response.status_code == 200, response.text
    assert response.headers["content-disposition"] == 'attachment; filename="ecorise-export.json"'
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert set(body) == {"exported_at", "profile", "activities", "community"}
    assert body["profile"]["email"] == "user@example.com"
    assert body["activities"]["submissions"] == [{"notes": "biked"}]
    assert body["community"]["cheers"] == []
    assert body["exported_at"].endswith("+00:00")
    # Each service got the caller's token, unchanged.
    for route in routes.values():
        assert route.calls.last.request.headers["authorization"] == "Bearer token-abc"


@pytest.mark.asyncio
@pytest.mark.parametrize("part", ["profile", "activities", "community"])
@pytest.mark.parametrize(
    "failure",
    [Response(500), Response(404, json={"detail": "nope"}), httpx.ConnectError("down"), Response(200, content=b"not json")],
)
async def test_export_is_never_partial(client, part, failure):
    with respx.mock:
        mocked = _mock_export()
        if isinstance(failure, Exception):
            mocked[part].mock(side_effect=failure)
        else:
            mocked[part].mock(return_value=failure)
        response = await client.get("/v1/me/export", headers=BEARER)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "export_unavailable"
    assert "content-disposition" not in response.headers


@pytest.mark.asyncio
@respx.mock
async def test_export_with_a_bad_token_is_401(client):
    _mock_export(activities=Response(401, json={"error": {"code": "unauthorized", "message": "Authentication failed"}}))
    response = await client.get("/v1/me/export", headers=BEARER)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


@pytest.mark.asyncio
@respx.mock
async def test_export_and_deletion_need_a_bearer_token(client):
    export = respx.get(f"{AUTH}/users/me/export").mock(return_value=Response(200, json={}))
    delete = respx.delete(f"{AUTH}/users/me").mock(return_value=Response(202, json={}))
    assert (await client.get("/v1/me/export")).status_code == 401
    assert (await client.request("DELETE", "/v1/users/me", json={"password": "x"})).status_code == 401
    assert not export.called and not delete.called


@pytest.mark.asyncio
@respx.mock
async def test_account_deletion_forwards_the_password(client):
    route = respx.delete(f"{AUTH}/users/me").mock(return_value=Response(202, json={"message": "deleted"}))
    response = await client.request("DELETE", "/v1/users/me", headers=BEARER, json={"password": "Secret!123"})

    assert response.status_code == 202
    assert response.json() == {"message": "deleted"}
    sent = route.calls.last.request
    assert json.loads(sent.content) == {"password": "Secret!123"}
    assert sent.headers["authorization"] == "Bearer token-abc"


@pytest.mark.asyncio
@respx.mock
async def test_account_deletion_with_a_wrong_password_is_401(client):
    body = {"error": {"code": "unauthorized", "message": "Authentication failed"}}
    respx.delete(f"{AUTH}/users/me").mock(return_value=Response(401, json=body))
    response = await client.request("DELETE", "/v1/users/me", headers=BEARER, json={"password": "nope"})
    assert response.status_code == 401 and response.json() == body


@pytest.mark.asyncio
async def test_internal_user_deletion_is_not_exposed(client):
    for path in (f"/v1/internal/users/{uuid.uuid4()}", f"/internal/users/{uuid.uuid4()}"):
        assert (await client.delete(path, headers={"X-Internal-Secret": "x"})).status_code in (404, 405)


@pytest.mark.asyncio
async def test_internal_name_lookup_is_not_exposed(client):
    body = {"ids": [str(uuid.uuid4())]}
    for path in ("/v1/internal/users/names", "/internal/users/names", "/v1/users/names", "/users/names"):
        response = await client.post(path, headers={"X-Internal-Secret": "x"}, json=body)
        assert response.status_code == 404, path
