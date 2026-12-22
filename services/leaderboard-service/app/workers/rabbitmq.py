"""RabbitMQ consumer for ``activity.completed`` events.

Delivery guarantees:
- Each event carries an ``event_id``; applying it twice is a no-op (score_events PK), so
  at-least-once delivery from RabbitMQ is safe.
- Malformed messages go straight to the dead-letter queue (``<queue>.dead``).
- Processing errors (e.g. database down) are retried once by requeueing; a second failure
  dead-letters the message instead of looping forever. Before, errors were caught and the
  message was acknowledged, so the points were silently lost.

Changing queue arguments needs the old queue deleted once in an existing broker
(RabbitMQ UI, or `make deps-reset` locally); otherwise declaring it fails with PRECONDITION_FAILED.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import uuid
from dataclasses import dataclass
from typing import Any, Dict

import aio_pika
from aio_pika import ExchangeType
from prometheus_client import Counter, Gauge

from app.config_utils import ConfigMapper
from app.logging_config import get_logger
from app.services.community import InvalidImpact, clean_impact
from app.services.leaderboard import process_score_update

log = get_logger(__name__)

_consumer_task: asyncio.Task[None] | None = None

# Consumer state for /health: disabled (no RABBITMQ_URL), connecting, consuming, reconnecting.
_state = "disabled"
# Delay before reconnecting after a failure: doubles each time up to the max, and starts over
# once the consumer has connected again. Module-level so tests can shorten them.
RECONNECT_INITIAL_DELAY = 1.0
RECONNECT_MAX_DELAY = 30.0
# How often the dead-letter queue's depth is read for the metric (and so for the alert).
DEAD_LETTER_CHECK_SECONDS = 30.0

CONSUMER_UP = Gauge(
    "ecorise_leaderboard_consumer_up", "1 while the RabbitMQ consumer is connected and consuming."
)
CONSUMER_ENABLED = Gauge(
    "ecorise_leaderboard_consumer_enabled",
    "1 when RABBITMQ_URL is set, i.e. the consumer is meant to run (alerts only fire then).",
)
DEAD_LETTER_MESSAGES = Gauge(
    "ecorise_leaderboard_dead_letter_messages",
    "Messages waiting in the dead-letter queue: score events that could not be applied.",
)
EVENTS = Counter(
    "ecorise_leaderboard_events_total",
    "Score events received from RabbitMQ, by outcome.",
    ["outcome"],  # applied, duplicate, retried, dead_lettered, invalid
)

# Messages from before event ids existed: derive a stable id from the body, so an exact
# redelivery of the same message is still deduplicated.
_LEGACY_EVENT_NAMESPACE = uuid.UUID("6f1c1d0e-3a52-4c5e-9a57-2f4f3c1b7e10")


class InvalidMessage(ValueError):
    """The message can never be processed; dead-letter it."""


@dataclass(frozen=True)
class ScoreEventMessage:
    event_id: uuid.UUID
    user_id: uuid.UUID
    points: int
    occurred_at: dt.datetime | None
    activity_id: uuid.UUID | None = None
    impact: dict[str, float] | None = None


def parse_message(body: bytes, message_id: str | None = None) -> ScoreEventMessage:
    try:
        payload: Dict[str, Any] = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InvalidMessage(f"Body is not JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise InvalidMessage("Body must be a JSON object")

    try:
        user_id = uuid.UUID(str(payload["user_id"]))
        points = payload["points"]
        if isinstance(points, bool) or not isinstance(points, int) or points < 0:
            raise InvalidMessage("points must be a non-negative integer")
        raw_activity = payload.get("activity_id")
        activity_id = uuid.UUID(str(raw_activity)) if raw_activity else None
        impact = clean_impact(payload.get("impact"))
        raw_event_id = payload.get("event_id") or message_id
        event_id = (
            uuid.UUID(str(raw_event_id))
            if raw_event_id
            else uuid.uuid5(_LEGACY_EVENT_NAMESPACE, body.decode("utf-8"))
        )
        occurred_raw = payload.get("timestamp") or payload.get("occurred_at")
        occurred_at = dt.datetime.fromisoformat(occurred_raw) if occurred_raw else None
    except InvalidMessage:
        raise
    except InvalidImpact as exc:
        raise InvalidMessage(f"Invalid score event: {exc}") from exc
    except (KeyError, ValueError, TypeError) as exc:
        raise InvalidMessage(f"Invalid score event: {exc}") from exc

    return ScoreEventMessage(event_id, user_id, points, occurred_at, activity_id, impact)


async def _handle_message(message: aio_pika.abc.AbstractIncomingMessage) -> None:
    try:
        event = parse_message(message.body, message.message_id)
    except InvalidMessage as exc:
        log.error("Dead-lettering invalid leaderboard message", extra={"error": str(exc)})
        await message.reject(requeue=False)
        EVENTS.labels("invalid").inc()
        return

    try:
        result = await process_score_update(
            event_id=event.event_id,
            user_id=event.user_id,
            points=event.points,
            occurred_at=event.occurred_at,
            activity_id=event.activity_id,
            impact=event.impact,
        )
    except Exception as exc:  # pylint: disable=broad-except
        retry = not message.redelivered
        log.error(
            "Failed to apply leaderboard event",
            extra={"event_id": str(event.event_id), "error": str(exc), "will_retry": retry},
        )
        await message.nack(requeue=retry)
        EVENTS.labels("retried" if retry else "dead_lettered").inc()
        return

    await message.ack()
    EVENTS.labels("applied" if getattr(result, "applied", True) else "duplicate").inc()


async def _watch_dead_letters(channel: aio_pika.abc.AbstractChannel, queue_name: str) -> None:
    """Keep DEAD_LETTER_MESSAGES current: a passive declare reads the queue's message count."""
    while True:
        try:
            queue = await channel.declare_queue(queue_name, passive=True)
            DEAD_LETTER_MESSAGES.set(queue.declaration_result.message_count or 0)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pylint: disable=broad-except
            log.warning("Could not read the dead-letter queue depth", extra={"error": str(exc)})
        await asyncio.sleep(DEAD_LETTER_CHECK_SECONDS)


async def _consume(settings) -> None:
    connection = await aio_pika.connect_robust(settings.RABBITMQ_URL)
    try:
        channel = await connection.channel()
        await channel.set_qos(prefetch_count=10)

        exchange = await channel.declare_exchange(
            settings.RABBITMQ_EXCHANGE,
            ExchangeType.TOPIC,
            durable=True,
        )
        dead_letter_exchange = await channel.declare_exchange(
            f"{settings.RABBITMQ_EXCHANGE}.dlx",
            ExchangeType.FANOUT,
            durable=True,
        )
        dead_letter_queue = await channel.declare_queue(f"{settings.RABBITMQ_QUEUE}.dead", durable=True)
        await dead_letter_queue.bind(dead_letter_exchange)

        queue = await channel.declare_queue(
            settings.RABBITMQ_QUEUE,
            durable=True,
            arguments={"x-dead-letter-exchange": dead_letter_exchange.name},
        )
        await queue.bind(exchange, routing_key=settings.RABBITMQ_ROUTING_KEY)

        log.info(
            "RabbitMQ consumer started",
            extra={
                "exchange": settings.RABBITMQ_EXCHANGE,
                "queue": settings.RABBITMQ_QUEUE,
                "dead_letter_queue": dead_letter_queue.name,
                "routing_key": settings.RABBITMQ_ROUTING_KEY,
            },
        )

        await queue.consume(_handle_message)
        _set_state("consuming")
        # Its own channel: a failed passive declare closes the channel it ran on.
        watcher = asyncio.create_task(_watch_dead_letters(await connection.channel(), dead_letter_queue.name))
        try:
            await asyncio.Future()  # run forever
        finally:
            watcher.cancel()
    finally:
        await connection.close()


def _set_state(state: str) -> None:
    global _state
    _state = state
    CONSUMER_UP.set(1 if state == "consuming" else 0)
    CONSUMER_ENABLED.set(0 if state == "disabled" else 1)


def consumer_state() -> str:
    """disabled, connecting, consuming or reconnecting (reported by /health)."""
    return _state


async def _run_consumer(settings) -> None:
    """Keep a consumer running: retry every failure, including the very first connection.

    connect_robust() only reconnects a connection that was once established; if RabbitMQ
    refuses the first attempt (still starting, briefly down) it raises. Without this loop the
    consumer would stop for good while the service kept reporting healthy, and score events
    would pile up unconsumed or, before the queue is declared, be dropped.
    """
    delay = RECONNECT_INITIAL_DELAY
    while True:
        try:
            await _consume(settings)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pylint: disable=broad-except
            if _state == "consuming":
                delay = RECONNECT_INITIAL_DELAY  # it was working: start the backoff over
            _set_state("reconnecting")
            log.warning(
                "RabbitMQ consumer failed, retrying",
                extra={"error": str(exc), "retry_in_seconds": delay},
            )
            await asyncio.sleep(delay)
            delay = min(delay * 2, RECONNECT_MAX_DELAY)


async def start_consumer() -> None:
    global _consumer_task
    settings = ConfigMapper.get()
    if not settings.RABBITMQ_URL:
        _set_state("disabled")
        return
    if _consumer_task is None or _consumer_task.done():
        _set_state("connecting")
        _consumer_task = asyncio.create_task(_run_consumer(settings))


async def stop_consumer() -> None:
    global _consumer_task
    if _consumer_task is not None:
        _consumer_task.cancel()
        try:
            await _consumer_task
        except asyncio.CancelledError:  # pragma: no cover
            pass
        _consumer_task = None
        _set_state("disabled")
        log.info("RabbitMQ consumer stopped")
