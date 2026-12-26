""""You and N others did this today", exact the moment you log.

The leaderboard's counters receive a log a moment after it's saved (outbox, RabbitMQ), so they
may or may not include it yet. Instead the gateway takes everyone *else* from the leaderboard
(``others``, ``others_logs``, ``others_impact``: the same whether the caller's events have
arrived or not) and adds the caller's own day for the activity, which activity-service returns
with the log (``today``: exact, under the per-user lock). See docs/architecture.md.

community-service decides which amounts may be shown (``amounts_shown``, ADR 0016). The caller's own
log never makes any appear here: not all of them, nor a metric community-service left out.
"""

from __future__ import annotations

import math
from typing import Any


def _impact(raw: Any) -> dict[str, float] | None:
    if not isinstance(raw, dict):
        return None
    impact: dict[str, float] = {}
    for metric, value in raw.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return None
        impact[str(metric)] = float(value)
    return impact


def _count(raw: Any) -> int | None:
    return raw if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0 else None


def with_this_log(together: dict[str, Any] | None, today: Any) -> dict[str, Any] | None:
    """Today's counters for the activity with the caller's logs added in (``includes_this_log``
    true). Falls back to the leaderboard's counters as they are (``includes_this_log`` false)
    when either side is missing a piece or they're about different days (around UTC midnight).
    With hidden amounts only the people are added up: ``logs`` is their number, as in community-service."""
    if not isinstance(together, dict):
        return None
    others = _count(together.get("others"))
    mine = today if isinstance(today, dict) else {}
    my_logs, my_impact = _count(mine.get("logs")), _impact(mine.get("impact"))
    as_they_are = {**together, "includes_this_log": False}
    if others is None or not my_logs or my_impact is None or mine.get("day") != together.get("since"):
        return as_they_are
    if together.get("amounts_shown") is not True:
        return {
            **together, "people": others + 1, "logs": others + 1, "impact": {}, "amounts_shown": False,
            "others_logs": None, "others_impact": None, "includes_this_log": True,
        }
    others_logs, others_impact = _count(together.get("others_logs")), _impact(together.get("others_impact"))
    shown = _impact(together.get("impact"))
    if others_logs is None or others_impact is None or shown is None:
        return as_they_are
    impact = {metric: others_impact.get(metric, 0.0) + my_impact.get(metric, 0.0) for metric in shown}
    return {
        **together,
        "people": others + 1,
        "logs": others_logs + my_logs,
        "impact": {m: round(v, 3) for m, v in impact.items() if round(v, 3) > 0},
        "includes_this_log": True,
    }
