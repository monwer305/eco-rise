from __future__ import annotations

from datetime import date
from uuid import UUID

from pydantic import BaseModel, Field

from eco_common.enums import ImpactMetric

# With fewer people, the caller included, a number says too much about each of them (ADR 0015)
MIN_PEOPLE = 10


class StoryWeek(BaseModel):
    starts_on: date
    ends_on: date


class StoryActivity(BaseModel):
    activity_id: UUID  # no logs or impact: taken from the total, they would tell what was left out
    people: int = Field(ge=MIN_PEOPLE)


class StoryTogether(BaseModel):
    people: int = Field(ge=MIN_PEOPLE, description="Different people, the caller included")
    logs: int
    impact: dict[ImpactMetric, float] = Field(description="Only metrics enough people contributed to")
    activities: list[StoryActivity] = Field(max_length=3, description="Those with the most people")


class StoryMilestone(BaseModel):
    metric: ImpactMetric
    threshold: int
    you_were_part: bool


class StoryPart(BaseModel):
    logs: int
    activities: int = Field(description="Different ones")
    impact: dict[ImpactMetric, float]
    cheers_received: int | None = Field(description="From others; null when there were none")


class Story(BaseModel):
    week: StoryWeek
    together: StoryTogether | None = Field(description="The same for everyone; null with too few people")
    shared_milestones: list[StoryMilestone] = Field(description="Reached together in the week")
    your_part: StoryPart | None = Field(description="Null without logs in the week")
