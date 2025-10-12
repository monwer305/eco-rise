from __future__ import annotations

import asyncio
import json
from typing import Any, Dict
from uuid import UUID

import aio_pika
from aio_pika import ExchangeType

from app.config_utils import ConfigMapper
from app.logging_config import get_logger
from app.services.leaderboard import process_score_update

log = get_logger(__name__)

_consumer_task: asyncio.Task[None] | None = None


async def _handle_message(message: aio_pika.IncomingMessage) -> None:
    async with message.process(requeue=False):
        try:
            payload: Dict[str, Any] = json.loads(message.body.decode("utf-8"))
            points = int(payload.get("points", 0))
            user_id = payload.get("user_id")
            if not points or not user_id:
                raise ValueError("Missing user_id or points")
            await process_score_update(UUID(str(user_id)), points)
        except Exception as exc:  # pragma: no cover - logging side effects
            log.error("Failed to process leaderboard message", extra={"error": str(exc)})


async def _consume(settings) -> None:
    connection = await aio_pika.connect_robust(settings.RABBITMQ_URL)
    try:
        channel = await connection.channel()
        await channel.set_qos(prefetch_count=1)

        exchange = await channel.declare_exchange(
            settings.RABBITMQ_EXCHANGE,
            ExchangeType.TOPIC,
            durable=True,
        )
        queue = await channel.declare_queue(settings.RABBITMQ_QUEUE, durable=True)
        await queue.bind(exchange, routing_key=settings.RABBITMQ_ROUTING_KEY)

        log.info(
            "RabbitMQ consumer started",
            extra={
                "exchange": settings.RABBITMQ_EXCHANGE,
                "queue": settings.RABBITMQ_QUEUE,
                "routing_key": settings.RABBITMQ_ROUTING_KEY,
            },
        )

        await queue.consume(_handle_message)
        await asyncio.Future()  # run forever
    finally:
        await connection.close()


async def start_consumer() -> None:
    global _consumer_task
    settings = ConfigMapper.get()
    if not settings.RABBITMQ_URL:
        return
    if _consumer_task is None or _consumer_task.done():
        _consumer_task = asyncio.create_task(_consume(settings))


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
