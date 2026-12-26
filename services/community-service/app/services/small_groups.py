"""Which amounts may be shown: only those with enough different people behind them (ADR 0016).

An "amount" is an activity's logs, or its impact in one metric. People and cheers aren't amounts:
they are always shown.
"""

from __future__ import annotations

from app.config_utils import ConfigMapper


def min_people() -> int:
    return ConfigMapper.get().COMMUNITY_MIN_PEOPLE
