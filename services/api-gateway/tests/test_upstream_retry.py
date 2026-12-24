"""Known issue #20: one retry when the upstream can't have seen the request, never otherwise."""

from __future__ import annotations

import httpx
import pytest
import respx
from httpx import Response

from app.services.http_client import _retryable
from app.services.registry import get_auth_client
from tests.conftest import AUTH

REGISTER = {"email": "a@example.com", "password": "pwd", "accept_terms": True}
DISCONNECTED = httpx.RemoteProtocolError("Server disconnected without sending a response.")


@pytest.mark.asyncio
@respx.mock
async def test_disconnect_before_response_is_retried_once_for_post(client):
    route = respx.post(f"{AUTH}/auth/register").mock(side_effect=[DISCONNECTED, Response(201, json={"id": "u1"})])

    response = await client.post("/v1/auth/register", json=REGISTER)

    assert response.status_code == 201
    assert route.call_count == 2


@pytest.mark.asyncio
@respx.mock
async def test_connect_error_is_retried_once(client):
    route = respx.post(f"{AUTH}/auth/register").mock(
        side_effect=[httpx.ConnectError("refused"), Response(201, json={"id": "u1"})]
    )

    assert (await client.post("/v1/auth/register", json=REGISTER)).status_code == 201
    assert route.call_count == 2


@pytest.mark.asyncio
@respx.mock
async def test_two_disconnects_in_a_row_give_503(client, caplog):
    route = respx.post(f"{AUTH}/auth/register").mock(side_effect=[DISCONNECTED, DISCONNECTED, Response(201)])

    response = await client.post("/v1/auth/register", json=REGISTER)

    assert response.status_code == 503
    assert response.json()["error"]["message"] == "Upstream service unavailable"
    assert route.call_count == 2
    failure = [r for r in caplog.records if r.getMessage() == "Upstream service unavailable"]
    assert failure and failure[-1].error_type == "RemoteProtocolError"


@pytest.mark.asyncio
@respx.mock
async def test_timeout_is_not_retried(client):
    route = respx.post(f"{AUTH}/auth/register").mock(side_effect=[httpx.ReadTimeout("slow"), Response(201)])

    response = await client.post("/v1/auth/register", json=REGISTER)

    assert response.status_code == 504
    assert route.call_count == 1


@pytest.mark.asyncio
@respx.mock
async def test_read_error_after_sending_is_not_retried(client):
    route = respx.post(f"{AUTH}/auth/register").mock(side_effect=[httpx.ReadError("reset"), Response(201)])

    assert (await client.post("/v1/auth/register", json=REGISTER)).status_code == 503
    assert route.call_count == 1


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("status", [500, 503, 409])
async def test_post_is_not_retried_after_a_response(client, status):
    route = respx.post(f"{AUTH}/auth/register").mock(side_effect=[Response(status, json={}), Response(201)])

    response = await client.post("/v1/auth/register", json=REGISTER)

    assert response.status_code == (502 if status >= 500 else status)
    assert route.call_count == 1


def test_disconnect_on_a_new_connection_is_not_retried():
    """It could be a crash mid-request: only a reused (idle, keep-alive) connection is safe."""
    assert _retryable(DISCONNECTED, opened_connection=False)
    assert not _retryable(DISCONNECTED, opened_connection=True)
    assert not _retryable(httpx.RemoteProtocolError("illegal header"), opened_connection=False)
    assert _retryable(httpx.ConnectError("refused"), opened_connection=True)


@pytest.mark.asyncio
async def test_idle_connections_expire_before_uvicorn_keepalive(app):
    pool = get_auth_client()._http()._transport._pool  # pylint: disable=protected-access
    assert pool._keepalive_expiry == 2.0  # pylint: disable=protected-access
