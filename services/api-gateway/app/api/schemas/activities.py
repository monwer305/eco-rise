"""Activity catalogue and submission bodies (mirror activity-service's ``app/schemas/``), plus
the gateway's own `together` on a new log."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, HttpUrl

from eco_common.pagination import Page

from app.api.schemas.community import ActivityTogether

_IMPACT = (
    "Real-world impact of one log, per metric (`co2_kg`, `water_l`, `waste_kg`, `trees`): a number, "
    'or `{"per": "<attribute>", "amount": <per unit>}`'
)
_DAILY_LIMIT = "Most logs per person per UTC day; null: no limit"
_COOLDOWN = "Seconds between two logs by one person; null or 0: none"

# --- requests ---


class ActivityCreate(BaseModel):
    """A new catalogue activity (admin)."""

    title: str
    description: str | None = None
    category: str
    points: int = Field(ge=0)
    image_url: HttpUrl | None = None
    metadata_schema: dict[str, Any] | None = Field(default=None, description="JSON Schema for a log's `attributes`")
    scoring_rule: dict[str, Any] | None = None
    impact: dict[str, Any] | None = Field(default=None, description=_IMPACT)
    daily_limit: int | None = Field(default=None, ge=1, le=1000, description=_DAILY_LIMIT)
    cooldown_seconds: int | None = Field(default=None, ge=0, le=604800, description=_COOLDOWN)


class ActivityUpdate(BaseModel):
    """Only the fields sent change (admin)."""

    title: str | None = None
    description: str | None = None
    category: str | None = None
    points: int | None = Field(default=None, ge=0)
    image_url: HttpUrl | None = None
    is_active: bool | None = None
    metadata_schema: dict[str, Any] | None = None
    scoring_rule: dict[str, Any] | None = None
    impact: dict[str, Any] | None = Field(default=None, description=_IMPACT)
    daily_limit: int | None = Field(default=None, ge=1, le=1000, description=_DAILY_LIMIT)
    cooldown_seconds: int | None = Field(default=None, ge=0, le=604800, description=_COOLDOWN)


class LogRequest(BaseModel):
    """Logging one activity."""

    activity_id: UUID
    proof_url: HttpUrl | None = None
    notes: str | None = None
    attributes: dict[str, Any] | None = Field(
        default=None, description="Details the activity asks for (its `metadata_schema`), e.g. a distance"
    )


# --- responses ---


class Activity(BaseModel):
    """Something people can do and log."""

    id: UUID
    title: str
    description: str | None
    category: str
    points: int
    image_url: HttpUrl | None
    metadata_schema: dict[str, Any] | None = Field(description="JSON Schema for a log's `attributes`")
    scoring_rule: dict[str, Any] | None
    impact: dict[str, Any] | None = Field(description=_IMPACT)
    daily_limit: int | None = Field(ge=1, le=1000, description=_DAILY_LIMIT)
    cooldown_seconds: int | None = Field(ge=0, le=604800, description=_COOLDOWN)
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ActivityPage(Page[Activity]):
    """A page of the catalogue."""


class Submission(BaseModel):
    """One logged activity."""

    id: UUID
    user_id: UUID
    activity_id: UUID
    earned_points: int | None
    impact: dict[str, float] | None = Field(description='What this log added, e.g. `{"co2_kg": 2.52}`')
    proof_url: HttpUrl | None
    notes: str | None
    created_at: datetime
    attributes: dict[str, Any] | None


class SubmissionPage(Page[Submission]):
    """A page of submissions, newest first."""


class LoggedSubmission(Submission):
    """The new log, plus who else did the same today."""

    together: ActivityTogether | None = Field(
        description="Today's counters for this activity (`others` = everyone but you); null when unavailable"
    )


class MyStats(BaseModel):
    """Everything the caller's logs add up to."""

    total_points: int
    total_logs: int
    impact: dict[str, float] = Field(description="Per metric, e.g. `co2_kg`")


class SubmissionExport(Submission):
    """One log in a data export, with the activity's title."""

    activity_title: str | None
    idempotency_key: str | None


class ActivitiesExport(BaseModel):
    """Everything activity-service keeps about the person."""

    submissions: list[SubmissionExport]
    stats: MyStats
