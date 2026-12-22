"""The RabbitMQ consumer must keep retrying, including when the very first connection fails."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.workers import rabbitmq


@pytest.fixture(autouse=True)
def fast_retries(monkeypatch):
    monkeypatch.setattr(rabbitmq, "RECONNECT_INITIAL_DELAY", 0.001)
    monkeypatch.setattr(rabbitmq, "RECONNECT_MAX_DELAY", 0.004)
    yield
    rabbitmq._set_state("disabled")


def test_first_connection_refused_is_retried_until_it_consumes(monkeypatch):
    attempts: list[str] = []
    delays: list[float] = []
    real_sleep = asyncio.sleep

    async def fake_consume(settings) -> None:
        attempts.append(rabbitmq.consumer_state())
        if len(attempts) <= 3:
            raise ConnectionRefusedError(111, "Connection refused")
        rabbitmq._set_state("consuming")
        await asyncio.Future()  # consume forever

    async def recording_sleep(delay: float) -> None:
        delays.append(delay)
        await real_sleep(0)

    monkeypatch.setattr(rabbitmq, "_consume", fake_consume)
    monkeypatch.setattr(rabbitmq.asyncio, "sleep", recording_sleep)

    async def scenario() -> None:
        rabbitmq._set_state("connecting")
        task = asyncio.create_task(rabbitmq._run_consumer(SimpleNamespace()))
        for _ in range(100):
            if rabbitmq.consumer_state() == "consuming":
                break
            await real_sleep(0)
        assert rabbitmq.consumer_state() == "consuming"
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert attempts == ["connecting", "reconnecting", "reconnecting", "reconnecting"]
    assert delays == [0.001, 0.002, 0.004]  # doubles, capped at the max


def test_backoff_starts_over_after_the_consumer_worked(monkeypatch):
    delays: list[float] = []
    real_sleep = asyncio.sleep
    calls = 0

    async def fake_consume(settings) -> None:
        nonlocal calls
        calls += 1
        if calls in (1, 2):
            raise ConnectionRefusedError(111, "Connection refused")
        if calls == 3:  # connects, then the connection breaks
            rabbitmq._set_state("consuming")
            raise ConnectionResetError("lost")
        await asyncio.Future()

    async def recording_sleep(delay: float) -> None:
        delays.append(delay)
        await real_sleep(0)

    monkeypatch.setattr(rabbitmq, "_consume", fake_consume)
    monkeypatch.setattr(rabbitmq.asyncio, "sleep", recording_sleep)

    async def scenario() -> None:
        task = asyncio.create_task(rabbitmq._run_consumer(SimpleNamespace()))
        for _ in range(100):
            if calls >= 4:
                break
            await real_sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert delays == [0.001, 0.002, 0.001]


def test_health_reports_the_consumer_state(client: TestClient):
    rabbitmq._set_state("reconnecting")
    response = client.get("/health")
    # Still healthy (leaderboards stay readable), but the state is visible.
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "consumer": "reconnecting"}
