from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, field_validator

from eco_common.enums import ImpactMetric
from eco_common.pagination import Page

from app.circles.schemas import CircleBlockExport, CircleExport, CircleRemovalExport, CircleReportExport
from app.services.community import InvalidImpact, Period, clean_impact


class LeaderboardEntry(BaseModel):
    """One place on a board. People are named only if they chose to be public."""

    rank: int
    user_id: UUID | None = Field(description="Only for public people; null when anonymous")
    anonymous: bool = Field(description="True unless the person chose to be shown by name")
    display_name: str | None = Field(default=None, description="Public people's chosen name, if any")
    avatar_url: str | None = Field(default=None, description="Public people's profile picture, if any; null when anonymous")
    total_points: int
    monthly_points: int


class UserLeaderboardSummary(BaseModel):
    user_id: UUID
    rank_global: int | None = None
    rank_monthly: int | None = None
    total_points: int
    monthly_points: int


class ScoreUpdateRequest(BaseModel):
    # Idempotency key chosen by the producer (activity-service sends the submission id).
    event_id: UUID
    user_id: UUID
    points: int = Field(ge=0)  # 0: an activity worth no points still counts in the shared totals
    occurred_at: datetime | None = None
    source: str = Field(default="activity_service", max_length=64)
    activity_id: UUID | None = None
    impact: dict[str, float] | None = None  # per eco_common ImpactMetric; unknown keys ignored

    @field_validator("impact", mode="before")
    @classmethod
    def _clean_impact(cls, value: Any) -> dict[str, float]:
        try:
            return clean_impact(value)
        except InvalidImpact as exc:
            raise ValueError(str(exc)) from exc


class ScoreUpdateResponse(BaseModel):
    user_id: UUID
    new_total_points: int
    new_monthly_points: int
    last_updated: datetime
    applied: bool  # False when this event_id had already been applied


class RecalculateResponse(BaseModel):
    status: str = "rebuild started"


class TogetherOut(BaseModel):
    """What people did together over a period. Counts only: nobody is named."""

    period: Period
    since: date | None = Field(description="First UTC day counted; null for all time")
    people: int = Field(description="Different people who logged something")
    logs: int = Field(description="Not the real figure when amounts_shown is false: then the number of people")
    impact: dict[str, float] = Field(
        description="Sum per metric: co2_kg, water_l, waste_kg, trees. A metric too few people contributed to "
        "is left out; empty when amounts_shown is false"
    )
    amounts_shown: bool = Field(
        description="False when too few people (under COMMUNITY_MIN_PEOPLE) are behind logs and impact to show "
        "them, or when showing them would give away another activity's (ADR 0016). Check it before using either"
    )
    cheers: int = Field(default=0, description="Cheers given to the people who did it, over the period")


class ActivityTogetherOut(TogetherOut):
    activity_id: UUID
    others: int | None = Field(
        default=None,
        description="People other than the caller (\"you and 213 others\"); only when logged in",
    )
    cheered: bool | None = Field(
        default=None, description="Whether the caller cheered this activity today; only when logged in"
    )
    others_logs: int | None = Field(
        default=None, description="Logs by everyone but the caller over the period; only when logged in and amounts_shown"
    )
    others_impact: dict[str, float] | None = Field(
        default=None, description="Impact of everyone but the caller over the period; only when logged in and amounts_shown"
    )


class RecentGroupOut(BaseModel):
    """Some people did one activity lately: a count, never who or exactly when."""

    activity_id: UUID
    people: int = Field(description="Different people (at least COMMUNITY_MIN_PEOPLE, default 3)")
    window: Literal["last_hour", "earlier"] = Field(
        description="last_hour: 10 to 70 minutes ago; earlier: 70 minutes to 24 hours ago"
    )


class ScoreExport(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    total_points: int
    monthly_points: int
    monthly_period: date
    last_updated: datetime


class ScoreEventExport(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_id: UUID
    points: int
    source: str
    activity_id: UUID | None = None
    impact: dict[str, float] | None = None
    occurred_at: datetime
    received_at: datetime


class CountedInExport(BaseModel):
    """A day on which the person was counted among those who did an activity."""

    model_config = ConfigDict(from_attributes=True)

    day: date
    activity_id: UUID


class CheerExport(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    day: date
    activity_id: UUID
    created_at: datetime


class SnapshotEntryExport(BaseModel):
    """The person's place in a stored leaderboard snapshot (admin recalculate)."""

    snapshot_type: str
    period_start: date | None = None
    period_end: date | None = None
    created_at: datetime
    rank: int | None = None
    total_points: int | None = None
    monthly_points: int | None = None


class CommunityExport(BaseModel):
    """Everything this service keeps about one person (data export, GDPR)."""

    user_id: UUID
    score: ScoreExport | None = Field(description="Null if they never logged anything")
    score_events: list[ScoreEventExport]
    counted_in: list[CountedInExport]
    cheers: list[CheerExport]
    leaderboard_snapshots: list[SnapshotEntryExport] = Field(default_factory=list)
    circles: list[CircleExport] = Field(default_factory=list)
    circle_removals: list[CircleRemovalExport] = Field(default_factory=list)
    circle_blocks: list[CircleBlockExport] = Field(default_factory=list)
    circle_reports: list[CircleReportExport] = Field(default_factory=list)


class CheersReceivedOut(BaseModel):
    """Cheers for one activity the caller logged on one UTC day."""

    day: date
    activity_id: UUID
    cheers: int = Field(description="Different other people who cheered this activity that day")


class CheersReceivedPage(Page[CheersReceivedOut]):
    """Cheers the caller's logs received, newest day first; only days and activities with cheers.
    `total` counts those items; `cheers` and `people` sum up the whole window."""

    days: int = Field(description="The window, in UTC days, today included")
    since: date = Field(description="First UTC day of the window")
    cheers: int = Field(description="All cheers received over the window (one per person, activity and day)")
    people: int = Field(description="Different people who cheered any of them over the window")


def _plain_title(value: str) -> str:
    # Cc: control characters. Cf: format characters, invisible ones included: bidi overrides,
    # zero-width space/joiners, BOM, soft hyphen.
    if any(unicodedata.category(ch) in ("Cc", "Cf") for ch in value):
        raise ValueError("can't contain control, format or bidi override characters")
    return value


_PLAIN_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _plain_date(value: Any) -> Any:
    """Only a YYYY-MM-DD string (or a date): no datetimes, timestamps or other ISO forms."""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if not isinstance(value, str) or not _PLAIN_DATE.fullmatch(value):
        raise ValueError("must be a date in YYYY-MM-DD form")
    return value


GoalTitle = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80), AfterValidator(_plain_title)
]
# Stored as numeric(16,3): anything below 0.001 would round to 0
GoalDate = Annotated[date, BeforeValidator(_plain_date)]
GoalTarget = Annotated[float, Field(strict=True, ge=0.001, le=1_000_000_000, allow_inf_nan=False)]


class GoalCreate(BaseModel):
    """A community goal. Dates are UTC days, both included, at most 366 days."""

    model_config = ConfigDict(extra="forbid")

    title: GoalTitle
    metric: ImpactMetric
    target: GoalTarget = Field(description="In the metric's unit")
    starts_on: GoalDate
    ends_on: GoalDate


class GoalUpdate(BaseModel):
    """Only the fields sent change; none of them can be null."""

    model_config = ConfigDict(extra="forbid")

    title: GoalTitle | None = None
    metric: ImpactMetric | None = None
    target: GoalTarget | None = None
    starts_on: GoalDate | None = None
    ends_on: GoalDate | None = None

    @field_validator("*")
    @classmethod
    def _not_null(cls, value: Any) -> Any:
        if value is None:
            raise ValueError("can't be null")
        return value


class GoalOut(BaseModel):
    id: UUID
    title: str
    metric: ImpactMetric
    target: float
    starts_on: date
    ends_on: date
    progress: float = Field(
        description="Everyone's impact in the metric over the period; may exceed target. Not the real figure "
        "when progress_shown is false: then 0, or the target once reached"
    )
    progress_shown: bool = Field(
        description="False when fewer than COMMUNITY_MIN_PEOPLE people contributed. Check it before using progress"
    )
    state: Literal["in_progress", "reached", "ended"] = Field(
        description="reached once the real progress >= target (during or after the period); ended = over, not reached"
    )


class CommunityGoalOut(BaseModel):
    goal: GoalOut | None = Field(
        description="Today's goal, else one that ended in the last 3 days, else null"
    )
