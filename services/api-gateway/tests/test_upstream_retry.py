"""Known issue #20: one retry when the upstream almost certainly hasn't processed the request."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator

import httpx
import pytest
import respx
from fastapi import HTTPException
from httpx import Response

from app.config_utils import ConfigMapper
from app.services.http_client import ServiceClient, _retryable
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


def test_retryable_rules():
    assert _retryable(DISCONNECTED, opened_connection=False)
    assert not _retryable(DISCONNECTED, opened_connection=True)
    assert not _retryable(httpx.RemoteProtocolError("illegal header"), opened_connection=False)
    assert not _retryable(httpx.ReadError("Server disconnected without sending a response."), opened_connection=False)
    assert _retryable(httpx.ConnectError("refused"), opened_connection=True)


# --- against a real local socket: the trace callback only runs with httpx's real transport ---

OK = b"HTTP/1.1 200 OK\r\ncontent-length: 2\r\n\r\nok"


@contextlib.asynccontextmanager
async def local_server(answers_per_connection: int) -> AsyncIterator[tuple[str, list[int]]]:
    """Each connection answers this many requests, then closes on the next one without a response.

    Yields the base URL and a list with the number of connections opened so far.
    """
    connections = [0]

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        connections[0] += 1
        answered = 0
        with contextlib.suppress(asyncio.IncompleteReadError, ConnectionError):  # client gone
            while await reader.readuntil(b"\r\n\r\n"):
                if answered == answers_per_connection:
                    break  # the request arrived just as the server closes: no response byte
                writer.write(OK)
                await writer.drain()
                answered += 1
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    service = ServiceClient(f"http://127.0.0.1:{port}", "local")
    try:
        yield service, connections
    finally:
        await service.aclose()
        server.close()


@pytest.mark.asyncio
async def test_disconnect_on_a_reused_connection_is_retried_on_a_new_one():
    async with local_server(answers_per_connection=1) as (service, connections):
        assert (await service.request("POST", "/x", content=b"1")).status_code == 200
        # The pooled connection is reused; the server closes it on this request (the race).
        response = await service.request("POST", "/x", content=b"2")

    assert response.status_code == 200
    assert connections[0] == 2


@pytest.mark.asyncio
async def test_disconnect_on_a_new_connection_is_not_retried():
    """It could be a crash mid-request: only a reused (idle, keep-alive) connection is retried."""
    async with local_server(answers_per_connection=0) as (service, connections):
        with pytest.raises(HTTPException) as failure:
            await service.request("POST", "/x", content=b"1")

    assert failure.value.status_code == 503
    assert connections[0] == 1


@pytest.mark.asyncio
async def test_idle_connections_expire_after_the_setting(monkeypatch):
    monkeypatch.setattr(ConfigMapper.get(), "UPSTREAM_KEEPALIVE_EXPIRY_SECONDS", 0.2)
    async with local_server(answers_per_connection=10) as (service, connections):
        await service.request("GET", "/x")
        await service.request("GET", "/x")
        assert connections[0] == 1  # reused while fresh
        await asyncio.sleep(0.4)
        await service.request("GET", "/x")
        assert connections[0] == 2  # expired: a new connection
