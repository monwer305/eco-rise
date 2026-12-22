"""Web sessions (X-Session-Mode: cookie), logout and CORS with credentials (ADR 0008)."""

from __future__ import annotations

import base64
import json
import time
from collections.abc import AsyncIterator

import httpx
import pytest
import pytest_asyncio
import respx
from httpx import Response

from tests.conftest import AUTH

WEB_ORIGIN = "http://localhost:8081"
COOKIE = {"X-Session-Mode": "cookie"}
BEARER = {"Authorization": "Bearer access-abc"}
LIFETIME = 7 * 24 * 3600


def fake_jwt(exp: int | None = None, marker: str = "a") -> str:
    """A token-shaped string with an exp claim (unsigned: the gateway never verifies it)."""

    def part(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()

    claims = {"type": "refresh", "jti": marker}
    if exp is not None:
        claims["exp"] = exp
    return f"{part({'alg': 'RS256'})}.{part(claims)}.sig-{marker}"


def tokens(refresh: str) -> dict[str, str]:
    return {"access_token": "access-new", "refresh_token": refresh, "token_type": "bearer"}


def cookie_attrs(set_cookie: str) -> tuple[str, str, dict[str, str]]:
    first, *rest = [p.strip() for p in set_cookie.split(";")]
    name, _, value = first.partition("=")
    attrs: dict[str, str] = {}
    for item in rest:
        key, _, val = item.partition("=")
        attrs[key.lower()] = val
    return name, value, attrs


@pytest_asyncio.fixture
async def web(monkeypatch) -> AsyncIterator[httpx.AsyncClient]:
    """A gateway with the web app's origin in CORS_ALLOW_ORIGINS."""
    from app.main import create_app
    from app.services.registry import close_clients

    monkeypatch.setenv("CORS_ALLOW_ORIGINS", WEB_ORIGIN)
    application = create_app()
    transport = httpx.ASGITransport(app=application, client=("203.0.113.7", 50000))
    async with httpx.AsyncClient(transport=transport, base_url="http://gateway.test") as c:
        yield c
    await close_clients()
    monkeypatch.delenv("CORS_ALLOW_ORIGINS")
    create_app()  # restore settings for later tests


# --- login ---


@pytest.mark.asyncio
@respx.mock
async def test_login_without_header_keeps_the_token_in_the_body(client):
    refresh = fake_jwt(int(time.time()) + LIFETIME)
    respx.post(f"{AUTH}/auth/login").mock(return_value=Response(200, json=tokens(refresh)))

    response = await client.post("/v1/auth/login", json={"email": "a@example.com", "password": "pwd"})

    assert response.status_code == 200
    assert response.json()["refresh_token"] == refresh
    assert "set-cookie" not in response.headers


@pytest.mark.asyncio
@respx.mock
async def test_login_in_cookie_mode_moves_the_token_into_an_httponly_cookie(client):
    refresh = fake_jwt(int(time.time()) + LIFETIME)
    route = respx.post(f"{AUTH}/auth/login").mock(return_value=Response(200, json=tokens(refresh)))
    body = {"email": "a@example.com", "password": "pwd"}

    response = await client.post("/v1/auth/login", json=body, headers=COOKIE)

    assert response.status_code == 200
    assert response.json() == {"access_token": "access-new", "token_type": "bearer"}
    assert json.loads(route.calls.last.request.content) == body
    assert "cookie" not in route.calls.last.request.headers
    name, value, attrs = cookie_attrs(response.headers["set-cookie"])
    assert (name, value) == ("ecorise_refresh", refresh)
    assert attrs["path"] == "/v1/auth"
    assert attrs["samesite"].lower() == "strict"
    assert "httponly" in attrs and "secure" in attrs
    assert "domain" not in attrs
    assert LIFETIME - 5 <= int(attrs["max-age"]) <= LIFETIME


@pytest.mark.asyncio
@respx.mock
async def test_cookie_max_age_falls_back_to_the_setting_without_exp(client):
    respx.post(f"{AUTH}/auth/login").mock(return_value=Response(200, json=tokens("opaque-token")))

    response = await client.post("/v1/auth/login", json={}, headers=COOKIE)

    _, value, attrs = cookie_attrs(response.headers["set-cookie"])
    assert value == "opaque-token"
    assert attrs["max-age"] == "604800"


@pytest.mark.asyncio
@respx.mock
async def test_cookie_domain_and_secure_come_from_settings(monkeypatch):
    from app.main import create_app
    from app.services.registry import close_clients

    respx.post(f"{AUTH}/auth/login").mock(return_value=Response(200, json=tokens(fake_jwt(int(time.time()) + 60))))
    monkeypatch.setenv("REFRESH_COOKIE_DOMAIN", "ecorise.test")
    monkeypatch.setenv("REFRESH_COOKIE_SECURE", "false")
    monkeypatch.setenv("REFRESH_COOKIE_NAME", "sid")
    application = create_app()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application), base_url="http://gw") as c:
            response = await c.post("/v1/auth/login", json={}, headers=COOKIE)
        name, _, attrs = cookie_attrs(response.headers["set-cookie"])
        assert name == "sid"
        assert attrs["domain"] == "ecorise.test"
        assert "secure" not in attrs
    finally:
        await close_clients()
        for key in ("REFRESH_COOKIE_DOMAIN", "REFRESH_COOKIE_SECURE", "REFRESH_COOKIE_NAME"):
            monkeypatch.delenv(key)
        create_app()


@pytest.mark.asyncio
@respx.mock
async def test_failed_login_in_cookie_mode_passes_through_without_cookie(client):
    respx.post(f"{AUTH}/auth/login").mock(
        return_value=Response(401, json={"error": {"code": "unauthorized", "message": "Authentication failed"}})
    )

    response = await client.post("/v1/auth/login", json={}, headers=COOKIE)

    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Authentication failed"
    assert "set-cookie" not in response.headers


# --- refresh ---


@pytest.mark.asyncio
@respx.mock
async def test_refresh_from_the_cookie_sets_the_rotated_cookie(client):
    old, new = fake_jwt(int(time.time()) + 100, "old"), fake_jwt(int(time.time()) + LIFETIME, "new")
    route = respx.post(f"{AUTH}/auth/refresh").mock(return_value=Response(200, json=tokens(new)))

    response = await client.post("/v1/auth/refresh", headers={**COOKIE, "Cookie": f"ecorise_refresh={old}"})

    assert response.status_code == 200
    assert response.json() == {"access_token": "access-new", "token_type": "bearer"}
    sent = route.calls.last.request
    assert json.loads(sent.content) == {"refresh_token": old}
    assert sent.headers["content-type"] == "application/json"
    assert "cookie" not in sent.headers
    name, value, attrs = cookie_attrs(response.headers["set-cookie"])
    assert (name, value) == ("ecorise_refresh", new)
    assert int(attrs["max-age"]) > LIFETIME - 5


@pytest.mark.asyncio
@respx.mock
async def test_refresh_body_token_wins_over_the_cookie(client):
    route = respx.post(f"{AUTH}/auth/refresh").mock(return_value=Response(200, json=tokens("rotated")))

    response = await client.post(
        "/v1/auth/refresh",
        json={"refresh_token": "from-body"},
        headers={**COOKIE, "Cookie": "ecorise_refresh=from-cookie"},
    )

    assert response.status_code == 200
    assert json.loads(route.calls.last.request.content) == {"refresh_token": "from-body"}


@pytest.mark.asyncio
@respx.mock
async def test_refresh_without_header_ignores_the_cookie(client):
    route = respx.post(f"{AUTH}/auth/refresh").mock(
        return_value=Response(422, json={"error": {"code": "validation_error", "message": "Invalid request"}})
    )

    response = await client.post("/v1/auth/refresh", headers={"Cookie": "ecorise_refresh=from-cookie"})

    assert response.status_code == 422
    assert route.calls.last.request.content == b""
    assert "cookie" not in route.calls.last.request.headers
    assert "set-cookie" not in response.headers


@pytest.mark.asyncio
@respx.mock
async def test_refresh_without_header_is_plain_body_mode(client):
    respx.post(f"{AUTH}/auth/refresh").mock(return_value=Response(200, json=tokens("rotated")))

    response = await client.post("/v1/auth/refresh", json={"refresh_token": "t"})

    assert response.json()["refresh_token"] == "rotated"
    assert "set-cookie" not in response.headers


@pytest.mark.asyncio
@respx.mock
async def test_refresh_in_cookie_mode_without_any_token_is_401_and_calls_nothing(client):
    route = respx.post(f"{AUTH}/auth/refresh")

    response = await client.post("/v1/auth/refresh", headers=COOKIE)

    assert response.status_code == 401
    assert response.json() == {"error": {"code": "unauthorized", "message": "Authentication failed"}}
    assert not route.called
    assert "set-cookie" not in response.headers


@pytest.mark.asyncio
@respx.mock
async def test_refresh_rejected_by_auth_keeps_the_cookie(client):
    """Two tabs refresh with the same cookie: the loser's 401 must not delete the cookie the
    winner just rotated."""
    respx.post(f"{AUTH}/auth/refresh").mock(
        return_value=Response(401, json={"error": {"code": "unauthorized", "message": "Authentication failed"}})
    )

    response = await client.post("/v1/auth/refresh", headers={**COOKIE, "Cookie": "ecorise_refresh=already-rotated"})

    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Authentication failed"
    assert "set-cookie" not in response.headers


@pytest.mark.asyncio
@respx.mock
async def test_the_cookie_header_is_never_forwarded_downstream(client):
    routes = [
        respx.post(f"{AUTH}/auth/login").mock(return_value=Response(200, json=tokens("t1"))),
        respx.post(f"{AUTH}/auth/refresh").mock(return_value=Response(200, json=tokens("t2"))),
        respx.post(f"{AUTH}/auth/logout").mock(return_value=Response(204)),
        respx.post(f"{AUTH}/auth/logout-all").mock(return_value=Response(204)),
        respx.get(f"{AUTH}/users/me").mock(return_value=Response(200, json={"id": "u1"})),
    ]
    jar = {"Cookie": "ecorise_refresh=secret-token; other=x"}

    for mode in ({}, COOKIE):
        await client.post("/v1/auth/login", json={}, headers={**jar, **mode})
        await client.post("/v1/auth/refresh", headers={**jar, **mode})
        await client.post("/v1/auth/logout", json={"refresh_token": "b"}, headers={**jar, **mode})
        await client.post("/v1/auth/logout-all", headers={**jar, **mode, **BEARER})
        await client.get("/v1/users/me", headers={**jar, **mode, **BEARER})

    for route in routes:
        assert route.called
        for call in route.calls:
            assert "cookie" not in call.request.headers


# --- CSRF ---


@pytest.mark.asyncio
@respx.mock
async def test_cookie_mode_from_a_foreign_origin_is_403(web):
    route = respx.post(f"{AUTH}/auth/refresh")
    login = respx.post(f"{AUTH}/auth/login")
    logout = respx.post(f"{AUTH}/auth/logout")
    evil = {**COOKIE, "Origin": "http://evil.test", "Cookie": "ecorise_refresh=t"}

    for path, upstream in (("/v1/auth/refresh", route), ("/v1/auth/login", login), ("/v1/auth/logout", logout)):
        response = await web.post(path, headers=evil)
        assert response.status_code == 403, path
        assert response.json()["error"]["code"] == "csrf_rejected"
        assert "set-cookie" not in response.headers
        assert not upstream.called


@pytest.mark.asyncio
@respx.mock
async def test_cookie_mode_from_the_allowed_origin_works(web):
    respx.post(f"{AUTH}/auth/refresh").mock(return_value=Response(200, json=tokens("rotated")))

    response = await web.post(
        "/v1/auth/refresh", headers={**COOKIE, "Origin": WEB_ORIGIN, "Cookie": "ecorise_refresh=t"}
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == WEB_ORIGIN
    assert response.headers["access-control-allow-credentials"] == "true"
    assert cookie_attrs(response.headers["set-cookie"])[1] == "rotated"


@pytest.mark.asyncio
@respx.mock
async def test_cookie_mode_from_an_opaque_null_origin_is_403(web):
    route = respx.post(f"{AUTH}/auth/refresh")

    response = await web.post(
        "/v1/auth/refresh", headers={**COOKIE, "Origin": "null", "Cookie": "ecorise_refresh=t"}
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_rejected"
    assert not route.called


@pytest.mark.asyncio
@respx.mock
async def test_cookie_mode_with_cors_off_rejects_any_origin(client):
    route = respx.post(f"{AUTH}/auth/refresh")

    response = await client.post(
        "/v1/auth/refresh", headers={**COOKIE, "Origin": WEB_ORIGIN, "Cookie": "ecorise_refresh=t"}
    )

    assert response.status_code == 403
    assert not route.called


# --- logout ---


@pytest.mark.asyncio
@respx.mock
async def test_logout_with_body_token_forwards_it_and_clears_the_cookie(client):
    route = respx.post(f"{AUTH}/auth/logout").mock(return_value=Response(204))

    response = await client.post("/v1/auth/logout", json={"refresh_token": "mobile-token"})

    assert response.status_code == 204
    assert json.loads(route.calls.last.request.content) == {"refresh_token": "mobile-token"}
    name, _, attrs = cookie_attrs(response.headers["set-cookie"])
    assert name == "ecorise_refresh"
    assert attrs["max-age"] == "0" and attrs["path"] == "/v1/auth"


@pytest.mark.asyncio
@respx.mock
async def test_logout_in_cookie_mode_revokes_the_cookie_token(web):
    route = respx.post(f"{AUTH}/auth/logout").mock(return_value=Response(204))

    response = await web.post(
        "/v1/auth/logout", headers={**COOKIE, "Origin": WEB_ORIGIN, "Cookie": "ecorise_refresh=web-token"}
    )

    assert response.status_code == 204
    assert json.loads(route.calls.last.request.content) == {"refresh_token": "web-token"}
    _, _, attrs = cookie_attrs(response.headers["set-cookie"])
    assert attrs["max-age"] == "0"
    assert "httponly" in attrs and "secure" in attrs and attrs["samesite"].lower() == "strict"


@pytest.mark.asyncio
@respx.mock
async def test_logout_in_cookie_mode_without_a_cookie_is_still_204(client):
    route = respx.post(f"{AUTH}/auth/logout")

    response = await client.post("/v1/auth/logout", headers=COOKIE)

    assert response.status_code == 204
    assert not route.called
    assert cookie_attrs(response.headers["set-cookie"])[2]["max-age"] == "0"


@pytest.mark.asyncio
@respx.mock
async def test_logout_without_header_never_reads_the_cookie(client):
    route = respx.post(f"{AUTH}/auth/logout").mock(
        return_value=Response(422, json={"error": {"code": "validation_error", "message": "Invalid request"}})
    )

    await client.post("/v1/auth/logout", headers={"Cookie": "ecorise_refresh=web-token"})

    assert route.calls.last.request.content == b""


@pytest.mark.asyncio
@respx.mock
async def test_logout_all_needs_a_bearer_token(client):
    route = respx.post(f"{AUTH}/auth/logout-all")

    response = await client.post("/v1/auth/logout-all")

    assert response.status_code == 401
    assert not route.called


@pytest.mark.asyncio
@respx.mock
async def test_logout_all_forwards_the_bearer_and_clears_the_cookie(client):
    route = respx.post(f"{AUTH}/auth/logout-all").mock(return_value=Response(204))

    response = await client.post("/v1/auth/logout-all", headers=BEARER)

    assert response.status_code == 204
    assert route.calls.last.request.headers["authorization"] == BEARER["Authorization"]
    assert cookie_attrs(response.headers["set-cookie"])[2]["max-age"] == "0"


@pytest.mark.asyncio
@respx.mock
async def test_logout_all_passes_a_401_through(client):
    respx.post(f"{AUTH}/auth/logout-all").mock(
        return_value=Response(401, json={"error": {"code": "unauthorized", "message": "Authentication failed"}})
    )

    response = await client.post("/v1/auth/logout-all", headers=BEARER)

    assert response.status_code == 401
    assert "set-cookie" not in response.headers


# --- CORS ---


@pytest.mark.asyncio
async def test_preflight_allows_credentials_and_the_session_header_for_the_web_origin(web):
    allowed = await web.options(
        "/v1/auth/refresh",
        headers={
            "Origin": WEB_ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type, x-session-mode",
        },
    )
    denied = await web.options(
        "/v1/auth/refresh",
        headers={
            "Origin": "http://evil.test",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "x-session-mode",
        },
    )

    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == WEB_ORIGIN
    assert allowed.headers["access-control-allow-credentials"] == "true"
    assert "x-session-mode" in allowed.headers["access-control-allow-headers"].lower()
    assert denied.status_code == 400
    # Without Allow-Origin the browser blocks the request (Starlette still lists credentials).
    assert "access-control-allow-origin" not in denied.headers


@pytest.mark.asyncio
async def test_preflight_from_a_foreign_origin_is_refused(web):
    response = await web.options(
        "/v1/auth/login",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type, x-session-mode",
        },
    )

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


@pytest.mark.parametrize(
    "value",
    ['["*"]', "http://localhost:8081/", "http://localhost:8081/app", "localhost:8081",
     "ftp://x.example", "https://App.Example.org", "http://ok.example,*"],
)
def test_invalid_cors_origins_refuse_to_start(monkeypatch, value):
    from app.main import create_app

    monkeypatch.setenv("CORS_ALLOW_ORIGINS", value)
    try:
        with pytest.raises(ValueError, match="CORS_ALLOW_ORIGINS"):
            create_app()
    finally:
        monkeypatch.delenv("CORS_ALLOW_ORIGINS")
        create_app()


def test_several_exact_origins_are_accepted(monkeypatch):
    from app.config_utils import ConfigMapper
    from app.main import create_app

    monkeypatch.setenv("CORS_ALLOW_ORIGINS", "http://localhost:8081, https://app.ecorise.org,http://[::1]:3000")
    try:
        create_app()
        assert ConfigMapper.get().CORS_ALLOW_ORIGINS == [
            "http://localhost:8081", "https://app.ecorise.org", "http://[::1]:3000",
        ]
    finally:
        monkeypatch.delenv("CORS_ALLOW_ORIGINS")
        create_app()


def test_wildcard_origin_with_credentials_is_refused(monkeypatch):
    from app.main import create_app

    monkeypatch.setenv("CORS_ALLOW_ORIGINS", "*")
    try:
        with pytest.raises(ValueError, match="never"):
            create_app()
    finally:
        monkeypatch.delenv("CORS_ALLOW_ORIGINS")
        create_app()


def test_token_max_age_never_trusts_more_than_the_shape():
    from app.api.session_cookie import token_max_age

    assert token_max_age(fake_jwt(int(time.time()) - 10)) == 0
    assert token_max_age("a.!!!.c") == 604800
    assert token_max_age(fake_jwt()) == 604800
    # exp=1e400 is float("inf") once parsed: int() overflows.
    huge = "x." + base64.urlsafe_b64encode(b'{"exp": 1e400}').rstrip(b"=").decode() + ".y"
    assert token_max_age(huge) == 604800
    nan = "x." + base64.urlsafe_b64encode(b'{"exp": NaN}').rstrip(b"=").decode() + ".y"
    assert token_max_age(nan) == 604800
    assert token_max_age("x." + base64.urlsafe_b64encode(b'{"exp": "soon"}').rstrip(b"=").decode() + ".y") == 604800
