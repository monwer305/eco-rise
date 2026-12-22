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

from app.config_utils import ConfigMapper
from app.logging_config import get_logger
from app.services.leaderboard import process_score_update

log = get_logger(__name__)

_consumer_task: asyncio.Task[None] | None = None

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
        if isinstance(points, bool) or not isinstance(points, int) or points <= 0:
            raise InvalidMessage("points must be a positive integer")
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
    except (KeyError, ValueError, TypeError) as exc:
        raise InvalidMessage(f"Invalid score event: {exc}") from exc

    return ScoreEventMessage(event_id, user_id, points, occurred_at)


async def _handle_message(message: aio_pika.abc.AbstractIncomingMessage) -> None:
    try:
        event = parse_message(message.body, message.message_id)
    except InvalidMessage as exc:
        log.error("Dead-lettering invalid leaderboard message", extra={"error": str(exc)})
        await message.reject(requeue=False)
        return

    try:
        await process_score_update(
            event_id=event.event_id,
            user_id=event.user_id,
            points=event.points,
            occurred_at=event.occurred_at,
        )
    except Exception as exc:  # pylint: disable=broad-except
        retry = not message.redelivered
        log.error(
            "Failed to apply leaderboard event",
            extra={"event_id": str(event.event_id), "error": str(exc), "will_retry": retry},
        )
        await message.nack(requeue=retry)
        return

    await message.ack()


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
        await asyncio.Future()  # run forever
    finally:
        await connection.close()


def _log_consumer_exit(task: asyncio.Task[None]) -> None:
    if not task.cancelled() and task.exception() is not None:
        log.error("RabbitMQ consumer stopped unexpectedly", extra={"error": str(task.exception())})


async def start_consumer() -> None:
    global _consumer_task
    settings = ConfigMapper.get()
    if not settings.RABBITMQ_URL:
        return
    if _consumer_task is None or _consumer_task.done():
        _consumer_task = asyncio.create_task(_consume(settings))
        _consumer_task.add_done_callback(_log_consumer_exit)


async def stop_consumer() -> None:
    global _consumer_task
    if _consumer_task is not None:
        _consumer_task.cancel()
        try:
            await _consumer_task
        except asyncio.CancelledError:  # pragma: no cover
            pass
        _consumer_task = None
        log.info("RabbitMQ consumer stopped")
