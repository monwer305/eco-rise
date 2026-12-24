"""X-Request-ID is returned to the caller and forwarded to auth (eco_common.request_id)."""

from __future__ import annotations

import functools
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config_utils import ConfigMapper
from app.services import profiles
from eco_common.request_id import reset_request_id, set_request_id


def test_responses_carry_the_request_id(client: TestClient) -> None:
    assert client.get("/health", headers={"X-Request-ID": "from-gateway-1"}).headers["X-Request-ID"] == "from-gateway-1"
    generated = client.get("/health", headers={"X-Request-ID": "not valid!"}).headers["X-Request-ID"]
    assert generated != "not valid!" and len(generated) == 32


@pytest.mark.asyncio
async def test_profile_lookups_forward_the_request_id(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"items": []})

    monkeypatch.setattr(httpx, "AsyncClient", functools.partial(httpx.AsyncClient, transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(ConfigMapper.get(), "AUTH_SERVICE_URL", "http://auth-service:8000")
    token = set_request_id("follow-me")
    try:
        await profiles.public_profiles([uuid.uuid4()])
    finally:
        reset_request_id(token)
    [request] = seen
    assert request.headers["X-Request-ID"] == "follow-me"
