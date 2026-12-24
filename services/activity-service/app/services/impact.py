"""Real-world impact of an activity (kg CO₂, litres of water, ...).

An activity's ``impact`` says what one log of it is worth, per metric (eco_common ImpactMetric):

    {"trees": 1}                                           # fixed, per log
    {"co2_kg": {"per": "distance_km", "amount": 0.21}}     # per unit of a submitted attribute
    {"co2_kg": 0.5, "waste_kg": {"per": "bags", "amount": 2}}

A submission's impact is computed once, when it's logged, and stored with it (like its points),
so changing an activity later doesn't rewrite history. Only metrics above zero are kept.

Trees are whole: ``trees`` is only ever a fixed whole number per log (the app shows trees as
whole numbers), never fractional and never per unit of an attribute.
"""

from __future__ import annotations

import math
from typing import Any

from fastapi import HTTPException, status

from eco_common.enums import IMPACT_METRICS, ImpactMetric

# One log can't claim more than this of any metric: keeps a typo ("distance_km": 1e9) from
# swamping everyone's shared totals. Generous on purpose; trust is light (docs/product.md).
MAX_IMPACT_PER_LOG = 10_000.0


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _as_float(value: int | float) -> float:
    """float() that can't overflow: a JSON int too big for a float counts as infinite (then capped)."""
    try:
        return float(value)
    except OverflowError:
        return math.inf if value > 0 else -math.inf


def _invalid(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=message)


def validate_impact(spec: dict[str, Any] | None) -> None:
    """Reject an activity impact definition that compute_impact couldn't use."""
    if not spec:
        return
    for metric, rule in spec.items():
        if metric not in IMPACT_METRICS:
            raise _invalid(f"Unknown impact metric '{metric}'; use one of: {', '.join(IMPACT_METRICS)}")
        if metric == ImpactMetric.TREES and not _is_number(rule):
            raise _invalid("Impact 'trees' must be a whole number per log, not counted per attribute")
        if _is_number(rule):
            amount = rule
            if metric == ImpactMetric.TREES and isinstance(rule, float) and not rule.is_integer():
                raise _invalid("Impact 'trees' must be a whole number per log")
        elif isinstance(rule, dict):
            per, amount = rule.get("per"), rule.get("amount")
            if not isinstance(per, str) or not per:
                raise _invalid(f"Impact '{metric}' needs 'per': the attribute it is counted per")
            if not _is_number(amount):
                raise _invalid(f"Impact '{metric}' needs a numeric 'amount'")
            if set(rule) - {"per", "amount"}:
                raise _invalid(f"Impact '{metric}' accepts only 'per' and 'amount'")
        else:
            raise _invalid(f"Impact '{metric}' must be a number or {{'per': ..., 'amount': ...}}")
        if amount < 0:
            raise _invalid(f"Impact '{metric}' can't be negative")
        if amount > MAX_IMPACT_PER_LOG:
            raise _invalid(f"Impact '{metric}' can be at most {MAX_IMPACT_PER_LOG:g}")


def compute_impact(spec: dict[str, Any] | None, attributes: dict[str, Any] | None) -> dict[str, float]:
    """The impact of one submission. A missing or non-numeric attribute counts as zero."""
    if not spec:
        return {}
    attributes = attributes or {}
    impact: dict[str, float] = {}
    for metric, rule in spec.items():
        if metric not in IMPACT_METRICS:
            continue
        if _is_number(rule):
            value = _as_float(rule)
        else:
            units = attributes.get(rule.get("per"))
            value = _as_float(units) * _as_float(rule.get("amount", 0)) if _is_number(units) else 0.0
        value = round(min(max(value, 0.0), MAX_IMPACT_PER_LOG), 3)
        if value > 0:
            impact[metric] = value
    return impact
