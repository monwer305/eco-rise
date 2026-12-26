"""What everyone reached together, worked out from the shared daily totals (ADR 0014).

Thresholds may be added, never changed or removed: nothing is stored, so taking one away would take
it from everyone who was part of it.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.enums import ImpactMetric

from app.cache import get_cache_client
from app.logging_config import get_logger
from app.milestones.schemas import NextTogether, ReachedTogether, SharedMilestones
from app.services.community import first_days_at, first_days_with

log = get_logger(__name__)

THRESHOLDS: dict[str, tuple[int, ...]] = {
    ImpactMetric.CO2_KG: (100, 1000, 10_000, 100_000, 1_000_000),
    ImpactMetric.TREES: (100, 1000, 10_000, 100_000),
    ImpactMetric.WATER_L: (10_000, 100_000, 1_000_000),
    ImpactMetric.WASTE_KG: (100, 1000, 10_000),
}
CACHE_KEY = "milestones:shared:v1"  # the same for everyone; a new version for another shape
CACHE_SECONDS = 60
REDIS_TIMEOUT_SECONDS = 0.5

Shared = dict[str, tuple[float, dict[int, dt.date]]]  # metric -> everyone's total, threshold -> day


async def _cached() -> Shared | None:
    """From Redis only: ``cache_get`` falls back to this process's memory, where replicas would differ."""
    try:
        async with asyncio.timeout(REDIS_TIMEOUT_SECONDS):
            client = await get_cache_client()
            payload = await client.get(CACHE_KEY) if client else None
        if not payload:
            return None
        return {
            metric: (total, {int(threshold): dt.date.fromisoformat(day) for threshold, day in days.items()})
            for metric, (total, days) in json.loads(payload).items()
        }
    except Exception as exc:
        log.warning("Shared milestones not read from Redis", extra={"error": type(exc).__name__})
        return None


async def _keep(shared: Shared) -> None:
    payload = {m: (total, {t: day.isoformat() for t, day in days.items()}) for m, (total, days) in shared.items()}
    try:
        async with asyncio.timeout(REDIS_TIMEOUT_SECONDS):
            client = await get_cache_client()
            if client:
                await client.set(CACHE_KEY, json.dumps(payload), ex=CACHE_SECONDS)
    except Exception as exc:
        log.warning("Shared milestones not kept in Redis", extra={"error": type(exc).__name__})


async def shared_milestones(session: AsyncSession, viewer: uuid.UUID) -> SharedMilestones:
    shared = await _cached()
    if shared is None:
        shared = await first_days_at(session, THRESHOLDS)
        await _keep(shared)
    joined = await first_days_with(session, viewer)  # the caller's own: never cached

    reached, coming = [], []
    for metric, thresholds in THRESHOLDS.items():
        total, days = shared[metric]
        first = joined[metric]
        reached += [
            ReachedTogether(metric=metric, threshold=t, reached_on=days[t], you_were_part=first is not None and first <= days[t])
            for t in thresholds if t in days
        ]
        left = [t for t in thresholds if t not in days]
        if total > 0 and left:
            coming.append(NextTogether(metric=metric, threshold=left[0], total=total))
    # Newest first; on one day by metric, the bigger ones first.
    order = list(THRESHOLDS)
    reached.sort(key=lambda m: (-m.reached_on.toordinal(), order.index(m.metric), -m.threshold))
    return SharedMilestones(reached=reached, next=coming)
