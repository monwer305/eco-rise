from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from eco_common.enums import ImpactMetric


class ReachedTogether(BaseModel):
    metric: ImpactMetric
    threshold: int
    reached_on: date = Field(description="The first UTC day everyone's total was at or above it")
    you_were_part: bool = Field(description="The caller's first log with this metric was accepted by the end of that day")


class NextTogether(BaseModel):
    metric: ImpactMetric
    threshold: int
    total: float = Field(description="Everyone's total so far")


class SharedMilestones(BaseModel):
    """Never who, how many people, or how much of it was the caller's."""

    reached: list[ReachedTogether] = Field(description="Newest first")
    next: list[NextTogether] = Field(description="Per metric that has started: the first one not reached yet")
