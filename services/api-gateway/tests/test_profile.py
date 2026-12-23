"""Settings and profile picture routes (Phase 2): pass-through, multipart unchanged, early 413."""

from __future__ import annotations

import json

import httpx
import pytest
import respx
from httpx import Response

from app.config_utils import ConfigMapper
from tests.conftest import AUTH

BEARER = {"Authorization": "Bearer token-abc"}
SETTINGS = {"units": "metric", "time_zone": "UTC", "language": "en", "notifications": {"cheers": True}}


@pytest.mark.asyncio
@respx.mock
async def test_settings_pass_through(client):
    get = respx.get(f"{AUTH}/users/me/settings").mock(return_value=Response(200, json=SETTINGS))
    patch = respx.patch(f"{AUTH}/users/me/settings").mock(return_value=Response(200, json=SETTINGS))

    assert (await client.get("/v1/users/me/settings", headers=BEARER)).json() == SETTINGS
    response = await client.patch("/v1/users/me/settings", headers=BEARER, json={"units": "imperial"})
    assert response.status_code == 200
    assert json.loads(patch.calls.last.request.content) == {"units": "imperial"}
    assert get.calls.last.request.headers["authorization"] == "Bearer token-abc"


@pytest.mark.asyncio
@respx.mock
async def test_settings_validation_errors_pass_through(client):
    body = {"error": {"code": "validation_error", "message": "Request is invalid"}}
    respx.patch(f"{AUTH}/users/me/settings").mock(return_value=Response(422, json=body))
    response = await client.patch("/v1/users/me/settings", headers=BEARER, json={"time_zone": "Mars/Olympus"})
    assert response.status_code == 422 and response.json() == body


@pytest.mark.asyncio
@respx.mock
async def test_routes_need_a_bearer_token_before_calling_auth(client):
    route = respx.route(host="localhost", port=8000).mock(return_value=Response(200))
    assert (await client.get("/v1/users/me/settings")).status_code == 401
    assert (await client.patch("/v1/users/me/settings", json={})).status_code == 401
    assert (await client.put("/v1/users/me/avatar", files={"file": ("a.png", b"x", "image/png")})).status_code == 401
    assert (await client.delete("/v1/users/me/avatar")).status_code == 401
    assert not route.called


@pytest.mark.asyncio
@respx.mock
async def test_avatar_upload_is_forwarded_byte_for_byte(client):
    route = respx.put(f"{AUTH}/users/me/avatar").mock(
        return_value=Response(200, json={"id": "u1", "avatar_url": "http://media/avatars/u1/x.webp"})
    )
    picture = bytes(range(256)) * 40  # binary, not valid UTF-8
    request = client.build_request("PUT", "/v1/users/me/avatar", headers=BEARER, files={"file": ("me.png", picture, "image/png")})
    sent_body = request.read()

    response = await client.send(request)

    assert response.status_code == 200
    assert response.json()["avatar_url"].endswith(".webp")
    downstream = route.calls.last.request
    assert downstream.content == sent_body
    assert downstream.headers["content-type"] == request.headers["content-type"]
    assert downstream.headers["content-type"].startswith("multipart/form-data; boundary=")
    assert downstream.headers["authorization"] == "Bearer token-abc"


@pytest.mark.asyncio
@respx.mock
async def test_avatar_upload_errors_pass_through(client):
    for status, code in ((413, "payload_too_large"), (415, "unsupported_media_type"), (422, "invalid_image")):
        body = {"error": {"code": code, "message": "no"}}
        respx.put(f"{AUTH}/users/me/avatar").mock(return_value=Response(status, json=body))
        response = await client.put("/v1/users/me/avatar", headers=BEARER, files={"file": ("a.png", b"x", "image/png")})
        assert response.status_code == status and response.json() == body


@pytest.mark.asyncio
@respx.mock
async def test_huge_uploads_are_refused_without_calling_auth(client):
    route = respx.put(f"{AUTH}/users/me/avatar").mock(return_value=Response(200, json={}))
    limit = ConfigMapper.get().AVATAR_UPLOAD_MAX_BYTES
    assert limit > 2 * 1024 * 1024

    too_big = await client.put(
        "/v1/users/me/avatar", headers=BEARER, files={"file": ("big.png", b"\0" * (limit + 1), "image/png")}
    )
    assert too_big.status_code == 413
    assert too_big.json()["error"]["code"] == "payload_too_large"

    async def chunks():  # no Content-Length: counted as it arrives
        for _ in range(limit // 65536 + 2):
            yield b"\0" * 65536

    streamed = await client.put(
        "/v1/users/me/avatar",
        headers={**BEARER, "content-type": "multipart/form-data; boundary=x"},
        content=chunks(),
    )
    assert streamed.status_code == 413
    assert not route.called


@pytest.mark.asyncio
@respx.mock
async def test_a_picture_just_under_the_limit_goes_through(client):
    route = respx.put(f"{AUTH}/users/me/avatar").mock(return_value=Response(200, json={}))
    picture = b"\0" * (2 * 1024 * 1024)
    response = await client.put("/v1/users/me/avatar", headers=BEARER, files={"file": ("a.png", picture, "image/png")})
    assert response.status_code == 200
    assert len(route.calls.last.request.content) > len(picture)


@pytest.mark.asyncio
@respx.mock
async def test_avatar_delete_and_storage_outage(client):
    respx.delete(f"{AUTH}/users/me/avatar").mock(return_value=Response(204))
    response = await client.delete("/v1/users/me/avatar", headers=BEARER)
    assert response.status_code == 204 and response.content == b""

    body = {"error": {"code": "avatars_unavailable", "message": "later"}}
    respx.put(f"{AUTH}/users/me/avatar").mock(return_value=Response(503, json=body))
    outage = await client.put("/v1/users/me/avatar", headers=BEARER, files={"file": ("a.png", b"x", "image/png")})
    # auth's deliberate 503 (picture storage down) reaches the app with its code...
    assert outage.status_code == 503 and outage.json() == body
    respx.delete(f"{AUTH}/users/me/avatar").mock(return_value=Response(503, json=body))
    assert (await client.delete("/v1/users/me/avatar", headers=BEARER)).json() == body
    # ...any other 5xx is still the generic 502, without details.
    respx.put(f"{AUTH}/users/me/avatar").mock(return_value=Response(503, text="upstream connect error at 10.0.0.5"))
    broken = await client.put("/v1/users/me/avatar", headers=BEARER, files={"file": ("a.png", b"x", "image/png")})
    assert broken.status_code == 502 and "10.0.0.5" not in broken.text
    respx.put(f"{AUTH}/users/me/avatar").mock(return_value=Response(500, json=body))
    assert (await client.put("/v1/users/me/avatar", headers=BEARER, files={"file": ("a.png", b"x", "image/png")})).status_code == 502


@pytest.mark.asyncio
@respx.mock
async def test_auth_unreachable_is_503(client):
    respx.put(f"{AUTH}/users/me/avatar").mock(side_effect=httpx.ConnectError("down"))
    response = await client.put("/v1/users/me/avatar", headers=BEARER, files={"file": ("a.png", b"x", "image/png")})
    assert response.status_code == 503
    assert "localhost" not in response.text


@pytest.mark.asyncio
@respx.mock
async def test_only_the_avatar_503_codes_pass_through(client):
    files = {"file": ("a.png", b"x", "image/png")}
    busy = {"error": {"code": "avatars_busy", "message": "Try again in a moment"}}
    respx.put(f"{AUTH}/users/me/avatar").mock(return_value=Response(503, json=busy, headers={"Retry-After": "5"}))
    response = await client.put("/v1/users/me/avatar", headers=BEARER, files=files)
    assert response.status_code == 503 and response.json() == busy
    assert response.headers["Retry-After"] == "5"

    # Any other 503 in the shared format is still the generic 502.
    other = {"error": {"code": "service_unavailable", "message": "database at 10.0.0.9 is down"}}
    respx.put(f"{AUTH}/users/me/avatar").mock(return_value=Response(503, json=other))
    response = await client.put("/v1/users/me/avatar", headers=BEARER, files=files)
    assert response.status_code == 502 and "10.0.0.9" not in response.text
    respx.delete(f"{AUTH}/users/me/avatar").mock(return_value=Response(503, json=other))
    assert (await client.delete("/v1/users/me/avatar", headers=BEARER)).status_code == 502

    # And other routes never pass a 503 through, even with an avatar code.
    respx.get(f"{AUTH}/users/me/settings").mock(return_value=Response(503, json=busy))
    assert (await client.get("/v1/users/me/settings", headers=BEARER)).status_code == 502


@pytest.mark.asyncio
@respx.mock
async def test_upload_rate_limit_passes_through(client):
    limited = {"error": {"code": "rate_limited", "message": "Too many picture uploads"}}
    respx.put(f"{AUTH}/users/me/avatar").mock(return_value=Response(429, json=limited, headers={"Retry-After": "1800"}))
    response = await client.put("/v1/users/me/avatar", headers=BEARER, files={"file": ("a.png", b"x", "image/png")})
    assert response.status_code == 429 and response.headers["Retry-After"] == "1800"
