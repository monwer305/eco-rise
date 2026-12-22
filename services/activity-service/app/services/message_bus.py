from __future__ import annotations

import asyncio
import json
from typing import Any, Dict

import aio_pika
from aio_pika import ExchangeType

from app.config_utils import ConfigMapper
from app.logging_config import get_logger

log = get_logger(__name__)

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


async def publish_activity_completed(
    *,
    event_id: str,
    user_id: str,
    activity_id: str,
    points: int,
    timestamp: str,
    impact: dict[str, float] | None = None,
) -> None:
    """Publish one award; raises unless the broker confirms it reached a queue.

    event_id (the submission id) lets the consumer drop duplicates. Callers (the award outbox)
    retry on any exception, so nothing here may swallow an error.
    """
    settings = ConfigMapper.get()
    if not settings.RABBITMQ_URL:
        raise RuntimeError("RABBITMQ_URL is not set")

    await _ensure_connection()
    if not _exchange:
        raise RuntimeError("RabbitMQ publisher is not ready")
    message: Dict[str, Any] = {
        "event": "activity.completed",
        "event_id": event_id,
        "user_id": user_id,
        "activity_id": activity_id,
        "points": points,
        "impact": impact or {},
        "timestamp": timestamp,
    }
    await _exchange.publish(
        aio_pika.Message(
            body=json.dumps(message).encode("utf-8"),
            content_type="application/json",
            message_id=event_id,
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
