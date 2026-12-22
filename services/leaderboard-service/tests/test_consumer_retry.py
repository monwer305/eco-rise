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


# --- metrics -------------------------------------------------------------------------------


def test_consumer_up_gauge_follows_the_state():
    rabbitmq._set_state("consuming")
    assert rabbitmq.CONSUMER_UP._value.get() == 1
    rabbitmq._set_state("reconnecting")
    assert rabbitmq.CONSUMER_UP._value.get() == 0
    assert rabbitmq.CONSUMER_ENABLED._value.get() == 1
    rabbitmq._set_state("disabled")  # RABBITMQ_URL unset: down on purpose, nothing to alert on
    assert rabbitmq.CONSUMER_UP._value.get() == 0
    assert rabbitmq.CONSUMER_ENABLED._value.get() == 0


def test_dead_letter_depth_is_read_into_the_gauge(monkeypatch):
    class FakeQueue:
        def __init__(self, count: int) -> None:
            self.declaration_result = SimpleNamespace(message_count=count)

    class FakeChannel:
        def __init__(self) -> None:
            self.counts = iter([3, 0])
            self.calls: list[tuple[str, bool]] = []

        async def declare_queue(self, name: str, passive: bool = False):
            self.calls.append((name, passive))
            return FakeQueue(next(self.counts))

    channel = FakeChannel()
    seen: list[float] = []
    real_sleep = asyncio.sleep

    async def fake_sleep(_delay: float) -> None:
        seen.append(rabbitmq.DEAD_LETTER_MESSAGES._value.get())
        if len(seen) == 2:
            raise asyncio.CancelledError
        await real_sleep(0)

    monkeypatch.setattr(rabbitmq.asyncio, "sleep", fake_sleep)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(rabbitmq._watch_dead_letters(channel, "leaderboard_queue.dead"))

    assert seen == [3, 0]
    assert channel.calls == [("leaderboard_queue.dead", True)] * 2  # passive: never creates it


class FakeMessage:
    def __init__(self, body: bytes, redelivered: bool = False) -> None:
        self.body = body
        self.message_id = None
        self.redelivered = redelivered
        self.outcome = None

    async def ack(self):
        self.outcome = "ack"

    async def nack(self, requeue: bool):
        self.outcome = f"nack(requeue={requeue})"

    async def reject(self, requeue: bool):
        self.outcome = f"reject(requeue={requeue})"


def _events(outcome: str) -> float:
    return rabbitmq.EVENTS.labels(outcome)._value.get()


@pytest.mark.parametrize(
    "result, redelivered, outcome, expected",
    [
        (SimpleNamespace(applied=True), False, "applied", "ack"),
        (SimpleNamespace(applied=False), False, "duplicate", "ack"),
        (RuntimeError("db down"), False, "retried", "nack(requeue=True)"),
        (RuntimeError("db down"), True, "dead_lettered", "nack(requeue=False)"),
    ],
)
def test_event_outcomes_are_counted(monkeypatch, result, redelivered, outcome, expected):
    async def fake_process(**kwargs):
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(rabbitmq, "process_score_update", fake_process)
    body = (
        '{"event_id": "6f1c1d0e-3a52-4c5e-9a57-2f4f3c1b7e10", "user_id": '
        '"0b1f8a6e-3c1e-4a8e-9b1a-1d2e3f4a5b6c", "points": 5, "timestamp": "2026-12-22T10:00:00+00:00"}'
    ).encode()
    message = FakeMessage(body, redelivered=redelivered)
    before = _events(outcome)

    asyncio.run(rabbitmq._handle_message(message))

    assert message.outcome == expected
    assert _events(outcome) == before + 1


def test_invalid_message_is_counted_and_dead_lettered():
    message = FakeMessage(b"not json")
    before = _events("invalid")
    asyncio.run(rabbitmq._handle_message(message))
    assert message.outcome == "reject(requeue=False)"
    assert _events("invalid") == before + 1
