"""ADR 0010 step 1: the consumer reads the v1 envelope and the legacy flat body (real Postgres)."""

from __future__ import annotations

import asyncio
import copy
import dataclasses
import datetime as dt
import json
import logging
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import func, select

from app.models import ScoreEvent, UserScore
from app.workers import rabbitmq
from app.workers.rabbitmq import InvalidMessage, parse_message
from tests.test_consumer_retry import FakeMessage

EXAMPLE = Path(__file__).resolve().parents[3] / "contracts/events/activity.logged.v1.example.json"


def _envelope(event_id: uuid.UUID, user_id: uuid.UUID, points: int = 10) -> dict[str, Any]:
    return {
        "event_id": str(event_id),
        "event_type": "activity.logged",
        "schema_version": 1,
        "occurred_at": "2026-12-23T08:30:00Z",
        "producer": "activity-service",
        "correlation_id": None,
        "data": {
            "user_id": str(user_id),
            "activity_id": str(uuid.uuid4()),
            "points": points,
            "impact": {"co2_kg": 0.8, "future_metric": 1},
        },
    }


def _legacy(event_id: uuid.UUID, user_id: uuid.UUID, points: int = 10) -> dict[str, Any]:
    return {
        "event": "activity.completed",
        "event_id": str(event_id),
        "user_id": str(user_id),
        "activity_id": str(uuid.uuid4()),
        "points": points,
        "impact": {"co2_kg": 0.8},
        "timestamp": "2026-12-23T08:30:00+00:00",
    }


async def _deliver(payload: dict[str, Any]) -> str | None:
    message = FakeMessage(json.dumps(payload).encode())
    await rabbitmq._handle_message(message)
    return message.outcome


async def _state(session_factory, user_id: uuid.UUID) -> tuple[int, int | None]:
    async with session_factory() as session:
        events = await session.scalar(
            select(func.count()).select_from(ScoreEvent)  # pylint: disable=not-callable
        )
        score = await session.get(UserScore, user_id)
    return events, score.total_points if score else None


# --- parsing --------------------------------------------------------------------------------


def test_committed_example_parses_as_the_consumer_expects() -> None:
    example = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    event = parse_message(EXAMPLE.read_bytes())
    assert event.event_id == uuid.UUID(example["event_id"])
    assert event.user_id == uuid.UUID(example["data"]["user_id"])
    assert event.activity_id == uuid.UUID(example["data"]["activity_id"])
    assert event.points == example["data"]["points"]
    assert event.impact == example["data"]["impact"]
    assert event.occurred_at is not None and event.occurred_at.utcoffset().total_seconds() == 0


def test_both_forms_map_to_the_same_score_update() -> None:
    event_id, user_id = uuid.uuid4(), uuid.uuid4()
    envelope, legacy = _envelope(event_id, user_id), _legacy(event_id, user_id)
    legacy["activity_id"] = envelope["data"]["activity_id"]
    assert parse_message(json.dumps(envelope).encode()) == parse_message(json.dumps(legacy).encode())


def test_step_two_body_is_read_as_the_envelope() -> None:
    """Envelope with the flat fields still at the top level (ADR 0010 step 2): data wins."""
    event_id, user_id = uuid.uuid4(), uuid.uuid4()
    body = {**_legacy(event_id, user_id, points=99), **_envelope(event_id, user_id, points=10)}
    assert parse_message(json.dumps(body).encode()).points == 10


def _mutate(path: str, value: Any) -> dict[str, Any]:
    body = copy.deepcopy(_envelope(uuid.uuid4(), uuid.uuid4()))
    *parents, key = path.split(".")
    target = body
    for parent in parents:
        target = target[parent]
    if value is _DROP:
        del target[key]
    else:
        target[key] = value
    return body


_DROP = object()


@pytest.mark.parametrize(
    "path, value",
    [
        ("event_type", "activity.deleted"),
        ("schema_version", 2),
        ("schema_version", True),
        ("schema_version", "1"),
        ("event_type", _DROP),
        ("producer", _DROP),
        ("occurred_at", "2026-12-23T08:30:00"),  # no zone
        ("data.points", -1),
        ("data.points", "10"),
        ("data.user_id", "not-a-uuid"),
        ("data.activity_id", _DROP),
        ("data.impact", {"co2_kg": "lots"}),
    ],
)
def test_invalid_or_unknown_envelopes_are_rejected(path: str, value: Any) -> None:
    with pytest.raises(InvalidMessage) as excinfo:
        parse_message(json.dumps(_mutate(path, value)).encode())
    if isinstance(value, str):
        assert value not in str(excinfo.value)  # path and rule only, never the value


def test_validation_errors_do_not_quote_the_user_id() -> None:
    body = _mutate("data.points", -1)
    with pytest.raises(InvalidMessage) as excinfo:
        parse_message(json.dumps(body).encode())
    assert body["data"]["user_id"] not in str(excinfo.value)
    assert "data.points" in str(excinfo.value)


# --- delivery -------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_legacy_body_is_counted(session_factory) -> None:
    user_id = uuid.uuid4()
    assert await _deliver(_legacy(uuid.uuid4(), user_id)) == "ack"
    assert await _state(session_factory, user_id) == (1, 10)


@pytest.mark.asyncio
async def test_envelope_is_counted(session_factory) -> None:
    user_id = uuid.uuid4()
    assert await _deliver(_envelope(uuid.uuid4(), user_id)) == "ack"
    assert await _state(session_factory, user_id) == (1, 10)


@pytest.mark.asyncio
async def test_done_at_changes_no_score_and_no_occurred_at(session_factory) -> None:
    user_id = uuid.uuid4()
    plain = _envelope(uuid.uuid4(), user_id)
    late = copy.deepcopy(plain)
    late["data"]["done_at"] = "2026-11-20T08:30:00Z"
    parsed, without = (parse_message(json.dumps(body).encode()) for body in (late, plain))
    assert parsed.done_at == dt.datetime(2026, 11, 20, 8, 30, tzinfo=dt.UTC)
    assert without.done_at is None and dataclasses.replace(parsed, done_at=None) == without
    assert await _deliver(late) == "ack"
    assert await _state(session_factory, user_id) == (1, 10)
    async with session_factory() as session:
        stored = await session.scalar(select(ScoreEvent.occurred_at))
    assert stored == dt.datetime(2026, 12, 23, 8, 30, tzinfo=dt.UTC)


@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["legacy", "envelope"])
async def test_same_event_in_both_forms_is_counted_once(session_factory, first: str) -> None:
    event_id, user_id = uuid.uuid4(), uuid.uuid4()
    forms = [_legacy(event_id, user_id), _envelope(event_id, user_id)]
    if first == "envelope":
        forms.reverse()
    assert [await _deliver(form) for form in forms] == ["ack", "ack"]
    assert await _state(session_factory, user_id) == (1, 10)


@pytest.mark.asyncio
async def test_unknown_version_is_dead_lettered_not_requeued(session_factory) -> None:
    user_id = uuid.uuid4()
    body = _envelope(uuid.uuid4(), user_id)
    body["schema_version"] = 2
    before = rabbitmq.EVENTS.labels("invalid")._value.get()
    assert await _deliver(body) == "reject(requeue=False)"
    assert rabbitmq.EVENTS.labels("invalid")._value.get() == before + 1
    assert await _state(session_factory, user_id) == (0, None)


# --- topology -------------------------------------------------------------------------------


class _FakeQueue:
    def __init__(self, name: str, arguments: dict | None) -> None:
        self.name, self.arguments, self.bindings = name, arguments, []

    async def bind(self, exchange, routing_key: str | None = None) -> None:
        self.bindings.append((exchange.name, routing_key))


class _FakeChannel:
    def __init__(self) -> None:
        self.queues: dict[str, _FakeQueue] = {}

    async def declare_exchange(self, name: str, *_args, **_kwargs):
        return SimpleNamespace(name=name)

    async def declare_queue(self, name: str, durable: bool = False, arguments: dict | None = None):
        assert durable
        self.queues[name] = _FakeQueue(name, arguments)
        return self.queues[name]


@pytest.mark.asyncio
async def test_queue_is_bound_to_both_keys_with_unchanged_arguments() -> None:
    settings = SimpleNamespace(
        RABBITMQ_EXCHANGE="eco.events",
        RABBITMQ_QUEUE="leaderboard_queue",
        RABBITMQ_ROUTING_KEY="activity.completed",
    )
    channel = _FakeChannel()
    queue, dead = await rabbitmq.declare_topology(channel, settings)

    assert queue.bindings == [("eco.events", "activity.completed"), ("eco.events", "activity.logged")]
    # Exactly the arguments the queue was always declared with (known issue #6).
    assert queue.arguments == {"x-dead-letter-exchange": "eco.events.dlx"}
    assert dead.name == "leaderboard_queue.dead" and dead.arguments is None
    assert dead.bindings == [("eco.events.dlx", None)]


# --- failure paths through _handle_message ----------------------------------------------------


@pytest.mark.parametrize(
    "redelivered, outcome, expected",
    [(False, "retried", "nack(requeue=True)"), (True, "dead_lettered", "nack(requeue=False)")],
)
def test_envelope_db_error_is_retried_once_then_dead_lettered(
    monkeypatch, redelivered: bool, outcome: str, expected: str
) -> None:
    calls: list[dict[str, Any]] = []

    async def failing_process(**kwargs):
        calls.append(kwargs)
        raise RuntimeError("db down")

    monkeypatch.setattr(rabbitmq, "process_score_update", failing_process)
    event_id = uuid.uuid4()
    message = FakeMessage(json.dumps(_envelope(event_id, uuid.uuid4())).encode(), redelivered=redelivered)
    before = rabbitmq.EVENTS.labels(outcome)._value.get()

    asyncio.run(rabbitmq._handle_message(message))

    assert message.outcome == expected
    assert rabbitmq.EVENTS.labels(outcome)._value.get() == before + 1
    assert calls[0]["event_id"] == event_id  # parsed as the envelope before the failure


@pytest.mark.parametrize(
    "field, value", [("event_type", "activity.deleted"), ("schema_version", True)]
)
def test_unknown_type_or_bool_version_is_dead_lettered_without_quoting(
    monkeypatch, caplog, field: str, value: Any
) -> None:
    async def must_not_run(**kwargs):
        raise AssertionError("an unsupported event must never be applied")

    monkeypatch.setattr(rabbitmq, "process_score_update", must_not_run)
    body = _envelope(uuid.uuid4(), uuid.uuid4())
    body[field] = value
    message = FakeMessage(json.dumps(body).encode())

    with caplog.at_level(logging.ERROR, logger=rabbitmq.log.name):
        asyncio.run(rabbitmq._handle_message(message))

    assert message.outcome == "reject(requeue=False)"
    logged = " ".join(f"{r.getMessage()} {getattr(r, 'error', '')}" for r in caplog.records)
    assert "Dead-lettering" in logged
    for quoted in (body["data"]["user_id"], body["event_id"], "activity.deleted", "True", "true"):
        assert quoted not in logged
