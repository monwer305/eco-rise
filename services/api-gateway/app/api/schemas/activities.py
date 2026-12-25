"""Activity catalogue and submission bodies (mirror activity-service's ``app/schemas/``), plus
the gateway's own `together` on a new log."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from eco_common.nouns import ActivityNoun
from eco_common.pagination import Page

from app.api.schemas.community import ActivityTogether, GoalContribution

_IMPACT = (
    "Real-world impact of one log, per metric (`co2_kg`, `water_l`, `waste_kg`, `trees`): a number, "
    'or `{"per": "<attribute>", "amount": <per unit>}`'
)
_NOUN = (
    "What its logs are called when counted, lower case as in mid-sentence (\"38 of 100 bike rides\"): "
    "1 to 40 characters each, on one line; null: none, say \"times\""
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
    noun: ActivityNoun | None = Field(default=None, description=_NOUN)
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
    noun: ActivityNoun | None = Field(default=None, description=_NOUN)
    daily_limit: int | None = Field(default=None, ge=1, le=1000, description=_DAILY_LIMIT)
    cooldown_seconds: int | None = Field(default=None, ge=0, le=604800, description=_COOLDOWN)


class LogRequest(BaseModel):
    """Logging one activity."""

    activity_id: UUID
    proof_url: HttpUrl | None = None
    # 500 at most, checked by activity-service (422); not a schema maxLength, which would be a
    # breaking change to the published /v1 contract.
    notes: str | None = Field(default=None, description="Up to 500 characters (longer is a 422)")
    attributes: dict[str, Any] | None = Field(
        default=None, description="Details the activity asks for (its `metadata_schema`), e.g. a distance"
    )
    done_seconds_ago: int | None = Field(
        default=None,
        ge=0,
        le=3_024_000,
        description=(
            "How many seconds before this request it was done (0 = just now, at most 35 days), e.g. "
            "for a log that waited offline. A whole number, else a 422. Leave it out when unknown: "
            "`done_at` is then null. Limits, points and today's counters go by when the log is "
            "received. A retry with the same `Idempotency-Key` keeps the first value"
        ),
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
    # Optional in the spec (added after /v1 was published), always sent by current services.
    noun: ActivityNoun | None = Field(default=None, description=_NOUN)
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


class MySubmission(Submission):
    """One of the caller's own logs. Only they see `done_at`: the admin list leaves it out."""

    # Optional in the spec (added after /v1 was published), always sent by current services.
    done_at: datetime | None = Field(
        default=None, description="When it was done (`done_seconds_ago`); null when the app didn't say"
    )


class MySubmissionPage(Page[MySubmission]):
    """A page of the caller's logs, newest first."""


class MyDayForActivity(BaseModel):
    """The caller's own logs of one activity on one UTC day, the new one included."""

    day: date = Field(description="The UTC day of the new log")
    logs: int = Field(description="Your logs of this activity that day, this one included")
    impact: dict[str, float] = Field(description="What they added up to, per metric")


class LoggedSubmission(MySubmission):
    """The new log, plus who else did the same today."""

    # Optional in the spec (added after /v1 was published), always sent by current services.
    today: MyDayForActivity | None = Field(
        default=None, description="Your own day for this activity, this log included"
    )
    together: ActivityTogether | None = Field(
        description=(
            "Today's counters for this activity: `people` = you and `others` (everyone but you), "
            "see `includes_this_log`; null when unavailable"
        )
    )
    goal_contribution: GoalContribution | None = Field(
        default=None,
        description=(
            "What this log adds to the community goal covering its day; null when there is none or "
            "it's unavailable. Not yet in the goal's `progress`, which catches up a moment later"
        ),
    )


class MyStats(BaseModel):
    """Everything the caller's logs add up to."""

    total_points: int
    total_logs: int
    impact: dict[str, float] = Field(description="Per metric, e.g. `co2_kg`")


class SubmissionExport(MySubmission):
    """One log in a data export, with the activity's title."""

    activity_title: str | None
    idempotency_key: str | None


class FavouriteExport(BaseModel):
    """One favourite in a data export (also those whose activity is no longer listed)."""

    activity_id: UUID
    activity_title: str | None
    position: int = Field(description="0 first")
    created_at: datetime


class ActivitiesExport(BaseModel):
    """The person's logs, their totals and their favourites."""

    submissions: list[SubmissionExport]
    stats: MyStats
    favourites: list[FavouriteExport] = Field(description="Every favourite, in order, hidden ones too")


MAX_FAVOURITES = 12


class FavouritesUpdate(BaseModel):
    """The whole new list of favourites, in order (`[]` clears it)."""

    model_config = ConfigDict(extra="forbid")

    activity_ids: list[UUID] = Field(
        max_length=MAX_FAVOURITES,
        json_schema_extra={"uniqueItems": True},
        description="At most 12, each once; activities listed now only",
    )


class Favourites(BaseModel):
    """The caller's favourite activities, in their order. Activities no longer listed are left
    out (and come back if they're listed again)."""

    items: list[Activity]
