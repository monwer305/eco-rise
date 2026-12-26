"""Schemas for the caller's milestones (ADR 0014): what was reached and on which day, no more."""

from __future__ import annotations

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, Field

from eco_common.enums import ImpactMetric


class MilestoneKind(StrEnum):
    LOGS = "logs"
    WEEKS = "weeks"
    IMPACT = "impact"


class Milestone(BaseModel):
    kind: MilestoneKind
    metric: ImpactMetric | None = Field(description="Only for `impact`")
    threshold: int
    reached_on: date = Field(description="The UTC day the log that reached it was done")


class WeeksTakenPart(BaseModel):
    total: int = Field(description="Different weeks (from Monday, UTC) with a log; it only grows")


class MyMilestones(BaseModel):
    weeks: WeeksTakenPart
    personal: list[Milestone] = Field(description="Newest first")
