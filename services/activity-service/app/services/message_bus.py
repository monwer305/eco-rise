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
            _channel = await _connection.channel()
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
) -> None:
    """Publish one award. event_id (the submission id) lets the consumer drop duplicates."""
    settings = ConfigMapper.get()
    if not settings.RABBITMQ_URL:
        return

    try:
        await _ensure_connection()
        if not _exchange:
            return
        message: Dict[str, Any] = {
            "event": "activity.completed",
            "event_id": event_id,
            "user_id": user_id,
            "activity_id": activity_id,
            "points": points,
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
        )
        log.debug(
            "Published activity event",
            extra={
                "user_id": user_id,
                "activity_id": activity_id,
                "points": points,
            },
        )
    except Exception as exc:  # pragma: no cover - logging fallback
        log.warning(
            "Failed to publish activity event",
            extra={"error": str(exc)},
        )


async def close_connection() -> None:
    global _connection, _channel, _exchange
    if _channel:
        await _channel.close()
    if _connection:
        await _connection.close()
    _connection = None
    _channel = None
    _exchange = None
