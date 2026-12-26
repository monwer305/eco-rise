"""The story of the last full week (`/me/story`, ADR 0015): community-service's ``app/story/schemas.py``
and the activities' names. A 200 of that service that doesn't fit it is a 502."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from pydantic import BaseModel, Field

from app.api.schemas.common import ImpactMetric


class StoryWeek(BaseModel):
    starts_on: date = Field(description="A Monday. The week is in UTC and by when logs were accepted")
    ends_on: date = Field(description="The Sunday after it")


class StoryActivity(BaseModel):
    activity_id: UUID
    title: str | None = Field(description="The activity's title; null when it's no longer listed")
    category: str | None = Field(description="Its category; null when it's no longer listed")
    people: int = Field(description="Different people who logged it that week")


class StoryTogether(BaseModel):
    """What everyone logged that week, the caller included."""

    people: int = Field(description="Different people")
    logs: int
    impact: dict[str, float] = Field(description="Sum per metric; not necessarily every metric that was logged")
    activities: list[StoryActivity] = Field(description="Up to three, most people first")


class StoryMilestone(BaseModel):
    metric: ImpactMetric
    threshold: int
    you_were_part: bool = Field(description="The caller had logged some of this metric by the end of the day it was reached")


class StoryPart(BaseModel):
    """The caller's own part of that week."""

    logs: int
    activities: int = Field(description="How many different ones")
    impact: dict[str, float] = Field(description="Sum per metric")
    cheers_received: int | None = Field(description="Cheers by others for what they logged; null when there were none")


class Story(BaseModel):
    """The last full week: what everyone did together, and the caller's part in it."""

    week: StoryWeek
    together: StoryTogether | None = Field(description="Null when there is too little to tell without pointing at people")
    shared_milestones: list[StoryMilestone] = Field(description="What everyone reached together that week")
    your_part: StoryPart | None = Field(description="Null without logs that week")
