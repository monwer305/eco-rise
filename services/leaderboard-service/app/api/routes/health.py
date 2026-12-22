from __future__ import annotations

from fastapi import APIRouter

from app.workers.rabbitmq import consumer_state

router = APIRouter(tags=["health"])


@router.get("/health")
async def healthcheck() -> dict[str, str]:
    # The consumer's state is reported, not enforced: leaderboards stay readable (and the HTTP
    # endpoint keeps taking scores) while it reconnects, so it must not fail the probes.
    return {"status": "ok", "consumer": consumer_state()}
