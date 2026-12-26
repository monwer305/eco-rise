"""Which amounts may be shown: only those with enough different people behind them (ADR 0016).

An "amount" is an activity's logs, or its impact in one metric. People and cheers aren't amounts:
they are always shown.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from eco_common.enums import IMPACT_METRICS

from app.config_utils import ConfigMapper

LOGS = "logs"


def min_people() -> int:
    return ConfigMapper.get().COMMUNITY_MIN_PEOPLE


@dataclass(frozen=True)
class Behind:
    """The people behind one amount of one activity."""

    people: int
    few: frozenset[UUID] = frozenset()  # who they are; only filled when they're below the floor


def shown_amounts(activities: Mapping[UUID, Mapping[str, Behind]], floor: int) -> dict[UUID, set[str]]:
    """Per activity, the amounts to show; none at all for a hidden activity. ``activities`` is
    everything done in the period, each with its ``logs`` and only the metrics it has.

    An activity fewer than ``floor`` people did is hidden, and so is a single metric fewer than
    ``floor`` people contributed to. What is hidden of an amount could still be read as the public
    total minus the visible activities, so when that rest comes from fewer than ``floor`` people
    together, the smallest visible activity that has the amount is hidden as well.
    """
    shown = {
        activity: {amount for amount, behind in amounts.items() if behind.people >= floor}
        if amounts[LOGS].people >= floor else set()
        for activity, amounts in activities.items()
    }
    for amount in (LOGS, *IMPACT_METRICS):
        having = {activity: amounts[amount] for activity, amounts in activities.items() if amount in amounts}
        hidden = [behind for activity, behind in having.items() if amount not in shown[activity]]
        together = set().union(*(behind.few for behind in hidden))
        if not hidden or len(together) >= floor or any(behind.people >= floor for behind in hidden):
            continue
        visible = [activity for activity in having if amount in shown[activity]]
        if visible:  # else the total has too few people as well, and isn't shown either
            shown[min(visible, key=lambda activity: (activities[activity][LOGS].people, activity))] = set()
    return shown
