"""The caller's milestones and everyone's (`/me/milestones`, ADR 0014). Mirrors activity-service's
``app/schemas/milestone.py`` and community-service's ``app/milestones/schemas.py``."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.api.schemas.common import ImpactMetric


class WeeksTakenPart(BaseModel):
    total: int = Field(description="Different weeks (from Monday, UTC) with a log of the caller's; it only grows")


class PersonalMilestone(BaseModel):
    kind: Literal["logs", "weeks", "impact"]
    metric: ImpactMetric | None = Field(description="Only for `impact`")
    threshold: int
    reached_on: date = Field(description="The UTC day the log that reached it was done; never changes")


class SharedMilestone(BaseModel):
    metric: ImpactMetric
    threshold: int
    reached_on: date = Field(description="The first UTC day everyone's total was at or above it")
    you_were_part: bool = Field(description="The caller had logged some of this metric by the end of that day")


class NextSharedMilestone(BaseModel):
    metric: ImpactMetric
    threshold: int
    total: float = Field(description="Everyone's total so far")


class SharedMilestones(BaseModel):
    """What everyone reached together: never who, or how many people."""

    reached: list[SharedMilestone] = Field(description="Newest first")
    next: list[NextSharedMilestone] = Field(description="Per metric that has started: the first one not reached yet")


class MyMilestones(BaseModel):
    """What the caller reached, and everyone together. A part that can't be loaded just now is null."""

    weeks: WeeksTakenPart | None = Field(description="Null when `personal` is unavailable")
    personal: list[PersonalMilestone] | None = Field(description="Newest first; empty before the first log")
    shared: SharedMilestones | None
    unavailable: list[Literal["personal", "shared"]] = Field(description="Parts that couldn't be loaded")
