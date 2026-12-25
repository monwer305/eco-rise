"""Request bodies over MAX_BODY_BYTES are a 413 the web app can read; uploads keep their own limit."""

from __future__ import annotations

import logging

import pytest
import respx
from httpx import ASGITransport, AsyncClient

from eco_common.logging import ConsoleFormatter
from app.config_utils import ConfigMapper
from app.main import create_app

ORIGIN = "http://localhost:8081"


@pytest.mark.asyncio
@respx.mock  # no downstream route: any call would fail the test
@pytest.mark.parametrize("chunked", [False, True])
async def test_a_body_over_the_limit_is_413(monkeypatch, caplog, chunked) -> None:
    monkeypatch.setattr(caplog.handler, "formatter", ConsoleFormatter())  # adds the request id
    monkeypatch.setenv("CORS_ALLOW_ORIGINS", ORIGIN)
    limit = ConfigMapper.set().MAX_BODY_BYTES

    async def chunks():
        for _ in range(limit // 65536 + 1):
            yield b" " * 65536

    transport = ASGITransport(app=create_app())
    async with AsyncClient(transport=transport, base_url="http://gateway.test") as client:
        with caplog.at_level(logging.INFO):
            refused = await client.post(
                "/v1/auth/login",
                content=chunks() if chunked else b" " * (limit + 1),
                headers={"X-Request-ID": "big-1", "Origin": ORIGIN},
            )
    assert refused.status_code == 413
    assert refused.json()["error"]["code"] == "body_too_large"
    assert refused.headers["X-Request-ID"] == "big-1"
    assert refused.headers["Access-Control-Allow-Origin"] == ORIGIN
    [line] = [text for text in caplog.text.splitlines() if "Request body too large" in text]
    assert "request_id=big-1" in line and "route=/v1/auth/login" in line


@pytest.mark.asyncio
@respx.mock
async def test_picture_uploads_are_left_to_their_route(client) -> None:
    huge = {"Authorization": "Bearer t", "Content-Length": str(50 * 1024 * 1024)}
    refused = await client.put("/v1/users/me/avatar", headers=huge, content=b"x")
    assert refused.status_code == 413
    assert refused.json()["error"] == {"code": "payload_too_large", "message": "The picture is too large"}
    for method, path in (("POST", "/v1/users/me/avatar"), ("PUT", "/v1/users/me/avatar/x"), ("PATCH", "/v1/users/me")):
        response = await client.request(method, path, headers=huge, content=b"x")
        assert (response.status_code, response.json()["error"]["code"]) == (413, "body_too_large")
