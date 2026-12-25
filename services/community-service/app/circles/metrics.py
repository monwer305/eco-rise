"""``ecorise_circle_reports_open``: counted in the database when Prometheus asks.

So every replica gives the same, current number, a restart loses nothing, and no job has to keep
it up to date. Prometheus is served by a thread of its own; the query runs on the app's loop.
"""

from __future__ import annotations

import asyncio
import math

from prometheus_client import Gauge

from app.circles.reports import count_open
from app.db import get_session_factory
from app.logging_config import get_logger

log = get_logger(__name__)

TIMEOUT_SECONDS = 3.0

REPORTS_OPEN = Gauge(
    "ecorise_circle_reports_open",
    "Reports about circles or their members that nobody has handled. The same on every replica: use max().",
)


async def _count() -> int:
    async with get_session_factory()() as session:
        return await count_open(session)


def serve_open_reports(loop: asyncio.AbstractEventLoop) -> None:
    """From now on, count when scraped. NaN when the database doesn't answer: unknown isn't 0."""

    def read() -> float:
        query, counting = _count(), None
        try:
            counting = asyncio.run_coroutine_threadsafe(query, loop)
            return float(counting.result(TIMEOUT_SECONDS))
        except Exception as exc:  # a scrape must still deliver the other metrics
            if counting is None:  # the loop has ended: nothing will ever run it
                query.close()
            else:
                counting.cancel()
            log.warning("Open reports not counted", extra={"error": type(exc).__name__})
            return math.nan

    REPORTS_OPEN.set_function(read)


def stop_serving() -> None:
    """The loop is about to end."""
    REPORTS_OPEN.set_function(lambda: math.nan)
