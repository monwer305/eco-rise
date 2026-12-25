from __future__ import annotations

import asyncio
import datetime as dt
import json
from typing import Any, Dict

import aio_pika
from aio_pika import ExchangeType
from eco_common.contracts.events import (
    ACTIVITY_LOGGED,
    LEGACY_ACTIVITY_COMPLETED,
    ActivityLoggedV1Event,
)
from pydantic import ValidationError

from app.config_utils import ConfigMapper
from app.logging_config import get_logger

log = get_logger(__name__)

PRODUCER = "activity-service"

_connection_lock = asyncio.Lock()
_connection: aio_pika.RobustConnection | None = None
_channel: aio_pika.abc.AbstractChannel | None = None
_exchange: aio_pika.abc.AbstractExchange | None = None


async def _ensure_connection() -> None:
    global _connection, _channel, _exchange
    settings = ConfigMapper.get()
    if not settings.RABBITMQ_URL:
        return

    async with _connection_lock:
        if _connection and _channel and _exchange:
            return
        try:
            _connection = await aio_pika.connect_robust(settings.RABBITMQ_URL)
            # Publisher confirms (the default) + on_return_raises: a mandatory message that no
            # queue receives makes publish() raise instead of being silently dropped.
            _channel = await _connection.channel(publisher_confirms=True, on_return_raises=True)
            await _channel.set_qos(prefetch_count=1)
            _exchange = await _channel.declare_exchange(
                settings.RABBITMQ_EXCHANGE,
                ExchangeType.TOPIC,
                durable=True,
            )
            log.info(
                "RabbitMQ publisher ready",
                extra={"exchange": settings.RABBITMQ_EXCHANGE},
            )
        except Exception as exc:  # pragma: no cover - network issues
            log.error("Failed to initialise RabbitMQ publisher", extra={"error": str(exc)})
            _connection = None
            _channel = None
            _exchange = None
            raise


def build_activity_logged(
    *,
    event_id: str,
    user_id: str,
    activity_id: str,
    points: int,
    occurred_at: dt.datetime,
    impact: dict[str, float] | None = None,
    correlation_id: str | None = None,
    done_at: dt.datetime | None = None,
) -> Dict[str, Any]:
    """The `activity.logged` v1 body (ADR 0010, step 2), with the legacy flat fields kept.

    The envelope comes from the eco_common contract models. For one release the flat
    `activity.completed` fields stay at the top level, exactly as before, so a consumer still on
    the flat parser reads the same values; they go in step 3. Raises ValueError when the award
    doesn't fit the contract (the message names the field paths and rules, never the values).
    correlation_id is the request id of the submission, kept by the outbox (None outside a request).
    done_at (when it was actually done, None if unknown) is only in `data`, never a flat field.
    """
    try:
        event = ActivityLoggedV1Event.model_validate(
            {
                "event_id": event_id,
                "event_type": ACTIVITY_LOGGED,
                "schema_version": 1,
                "occurred_at": occurred_at,
                "producer": PRODUCER,
                "correlation_id": correlation_id,
                "data": {
                    "user_id": user_id,
                    "activity_id": activity_id,
                    "points": points,
                    "impact": impact or {},
                    "done_at": done_at,
                },
            }
        )
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['type']}" for error in exc.errors()
        )
        raise ValueError(f"Award does not fit activity.logged v1: {problems}") from None

    message = event.model_dump(mode="json")
    message.update(
        {
            "event": LEGACY_ACTIVITY_COMPLETED,
            "user_id": user_id,
            "activity_id": activity_id,
            "points": points,
            "impact": impact or {},
            "timestamp": occurred_at.isoformat(),
        }
    )
    return message


async def publish_activity_logged(
    *,
    event_id: str,
    user_id: str,
    activity_id: str,
    points: int,
    occurred_at: dt.datetime,
    impact: dict[str, float] | None = None,
    correlation_id: str | None = None,
    done_at: dt.datetime | None = None,
) -> None:
    """Publish one award as `activity.logged` v1; raises unless the broker confirms it reached a queue.

    event_id (the submission id) lets the consumer drop duplicates. Callers (the award outbox)
    retry on any exception, so nothing here may swallow an error.
    """
    settings = ConfigMapper.get()
    if not settings.RABBITMQ_URL:
        raise RuntimeError("RABBITMQ_URL is not set")

    message = build_activity_logged(
        event_id=event_id,
        user_id=user_id,
        activity_id=activity_id,
        points=points,
        occurred_at=occurred_at,
        impact=impact,
        correlation_id=correlation_id,
        done_at=done_at,
    )
    await _ensure_connection()
    if not _exchange:
        raise RuntimeError("RabbitMQ publisher is not ready")
    await _exchange.publish(
        aio_pika.Message(
            body=json.dumps(message).encode("utf-8"),
            content_type="application/json",
            message_id=message["event_id"],
            # Survive a broker restart; the default is transient.
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        ),
        routing_key=settings.RABBITMQ_ROUTING_KEY,
        # The channel uses publisher confirms, but the broker also confirms a message that no
        # queue is bound to receive (e.g. before the leaderboard has declared its queue) and
        # drops it. mandatory makes that an error, so the award stays in the outbox.
        mandatory=True,
    )
    log.debug("Published activity event", extra={"event_id": event_id, "points": points})


async def close_connection() -> None:
    global _connection, _channel, _exchange
    if _channel:
        await _channel.close()
    if _connection:
        await _connection.close()
    _connection = None
    _channel = None
    _exchange = None
