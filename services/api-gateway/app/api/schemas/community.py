"""Leaderboard and community bodies (mirror community-service's ``app/schemas.py``)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from eco_common.pagination import Page

from app.api.schemas.common import ImpactMetric, Period

_IMPACT = (
    "Sum per metric: `co2_kg`, `water_l`, `waste_kg`, `trees`. A metric fewer than three people contributed to is "
    "left out; empty when `amounts_shown` is false"
)


def _shown(description: str) -> Any:
    """A boolean that is optional in the spec (added after /v1 was published), never null and always sent."""
    return Field(default=None, description=description, json_schema_extra=lambda schema: schema.pop("default", None))


class LeaderboardEntry(BaseModel):
    """One place on a board. People are named only if they chose to be public."""

    rank: int
    user_id: UUID | None = Field(description="Only for public people; null when anonymous")
    anonymous: bool = Field(description="True unless the person chose to be shown by name")
    display_name: str | None = Field(description="Public people's chosen name, if any; null when anonymous")
    avatar_url: str | None = Field(description="Public people's profile picture, if any; null when anonymous")
    total_points: int
    monthly_points: int


class LeaderboardPage(Page[LeaderboardEntry]):
    """A page of a leaderboard, best first."""


class MyRank(BaseModel):
    """The caller's places and points."""

    user_id: UUID
    rank_global: int | None = Field(description="Null before the first points")
    rank_monthly: int | None = Field(description="Null without points this month")
    total_points: int
    monthly_points: int


class Together(BaseModel):
    """What people did together over a period. Counts only: nobody is named."""

    period: Period
    since: date | None = Field(description="First UTC day counted; null for all time")
    people: int = Field(description="Different people who logged something")
    logs: int = Field(description="Not the real figure when `amounts_shown` is false: then the number of people")
    impact: dict[str, float] = Field(description=_IMPACT)
    amounts_shown: bool = _shown(
        "Check it before using `logs` or `impact`. False when fewer than three people (by default) are behind them, "
        "or when they would give away another activity's: say how many people, not how much"
    )
    cheers: int = Field(description="Cheers given to the people who did it, over the period")


class ActivityTogether(Together):
    """The same counters for one activity."""

    activity_id: UUID
    others: int | None = Field(description='People other than the caller ("you and 213 others"); null without a token')
    cheered: bool | None = Field(description="Whether the caller cheered this activity today; null without a token")
    # Optional in the spec (added after /v1 was published), always sent by current services.
    others_logs: int | None = Field(
        default=None, description="Logs by everyone but the caller over the period; null without a token or when `amounts_shown` is false"
    )
    others_impact: dict[str, float] | None = Field(
        default=None,
        description="What everyone but the caller added up to over the period; null without a token or when "
        "`amounts_shown` is false",
    )
    includes_this_log: bool | None = Field(
        default=None,
        description=(
            "Only in a new log's `together` (POST /v1/activities/log). True (normally): `people`, "
            "`logs` and `impact` include this log and your earlier ones today, however soon after "
            "logging. False when they couldn't be combined (e.g. around UTC midnight): the counters "
            "are then as the community counters had them and may not include it yet"
        ),
    )


class CommunityActivity(ActivityTogether):
    """One activity's counters in the community feed, with what it is."""

    title: str | None = Field(description="The activity's title; null when it's no longer listed")
    category: str | None = Field(description="Its category; null when it's no longer listed")


class ActivityTogetherPage(Page[CommunityActivity]):
    """Per activity, most people first."""


class RecentGroup(BaseModel):
    """Some people did one activity lately: a count, never who or exactly when."""

    activity_id: UUID
    title: str | None = Field(description="The activity's title; null when it's no longer listed")
    category: str | None = Field(description="Its category; null when it's no longer listed")
    people: int = Field(description="Different people (at least 3 by default; smaller groups aren't shown)")
    window: Literal["last_hour", "earlier"] = Field(
        description="last_hour: 10 to 70 minutes ago; earlier: 70 minutes to 24 hours ago"
    )


class RecentGroupPage(Page[RecentGroup]):
    """Groups who did the same activity lately: `last_hour` first, then `earlier`. `total` is the
    number of items returned and `offset` is always 0."""


_GOAL_TITLE = "1-80 characters after trimming; no control or bidi override characters"
_GOAL_TARGET = "In the metric's unit, 0.001 to 1,000,000,000"
_GOAL_DAYS = "UTC days, both included; a goal lasts at most 366 days and never overlaps another"


class CommunityGoalCreate(BaseModel):
    """A goal for everyone over a period (super admin)."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=80, description=_GOAL_TITLE)
    metric: ImpactMetric
    target: float = Field(ge=0.001, le=1_000_000_000, description=_GOAL_TARGET)
    starts_on: date = Field(description=_GOAL_DAYS)
    ends_on: date = Field(description=_GOAL_DAYS)


def _no_null_defaults(schema: dict[str, Any]) -> None:
    """Optional, but null isn't allowed: don't advertise a null default."""
    for prop in schema.get("properties", {}).values():
        prop.pop("default", None)


class CommunityGoalUpdate(BaseModel):
    """Only the fields sent change, and none may be null; the result is checked like a new goal.
    Once a goal has ended only `title` may change."""

    model_config = ConfigDict(extra="forbid", json_schema_extra=_no_null_defaults)

    title: str = Field(default=None, min_length=1, max_length=80, description=_GOAL_TITLE)
    metric: ImpactMetric = Field(default=None)
    target: float = Field(default=None, ge=0.001, le=1_000_000_000, description=_GOAL_TARGET)
    starts_on: date = Field(default=None, description=_GOAL_DAYS)
    ends_on: date = Field(default=None, description=_GOAL_DAYS)


class CommunityGoal(BaseModel):
    """One shared target for everyone. Progress counts everyone's logs, nobody is named."""

    id: UUID
    title: str
    metric: ImpactMetric
    target: float = Field(description="In the metric's unit")
    starts_on: date = Field(description="First UTC day")
    ends_on: date = Field(description="Last UTC day (included)")
    progress: float = Field(
        description="Everyone's impact in the metric over the period; may exceed target. Not the real figure when "
        "`progress_shown` is false: then 0, or the target once `reached`"
    )
    progress_shown: bool = _shown(
        "Check it before using `progress`. False when fewer than three people (by default) contributed; `state` is "
        "true either way"
    )
    state: Literal["in_progress", "reached", "ended"] = Field(
        description="`reached` once progress >= target (during or after the period); `ended`: over, not reached"
    )


class CurrentCommunityGoal(BaseModel):
    goal: CommunityGoal | None = Field(description="Today's goal, else one that ended in the last 3 days, else null")


class GoalContribution(BaseModel):
    """What one new log adds to the community goal that covers its day."""

    goal_id: UUID
    metric: ImpactMetric
    amount: float = Field(description="This log's own impact in the goal's metric; 0 when it has none in it")


class RecalculateResult(BaseModel):
    status: str = Field(description="`rebuild started`")


class ScoreExport(BaseModel):
    total_points: int
    monthly_points: int
    monthly_period: date
    last_updated: datetime


class ScoreEventExport(BaseModel):
    """Points received for one log."""

    event_id: UUID
    points: int
    source: str
    activity_id: UUID | None
    impact: dict[str, float] | None
    occurred_at: datetime
    received_at: datetime


class CountedInExport(BaseModel):
    """A day on which the person was counted among those who did an activity."""

    day: date
    activity_id: UUID


class CheerExport(BaseModel):
    day: date
    activity_id: UUID
    created_at: datetime


class SnapshotEntryExport(BaseModel):
    """The person's place in a stored leaderboard snapshot."""

    snapshot_type: str
    period_start: date | None
    period_end: date | None
    created_at: datetime
    rank: int | None
    total_points: int | None
    monthly_points: int | None


class CircleExport(BaseModel):
    """A circle the person is in: their own membership, nothing about the other members."""

    name: str
    role: str = Field(description="`owner` or `member`")
    joined_at: datetime
    consent_version: int = Field(description="The version of the consent text they agreed to")
    consented_at: datetime
    show_pair_totals: bool = Field(description="Whether they agreed to show the numbers of a circle of two")
    # Optional in the spec (added after /v1 was published), always sent by current services.
    idempotency_key: str | None = Field(default=None, description="The `Idempotency-Key` their app started it with")


class CircleRemovalExport(BaseModel):
    """The person was removed from a circle."""

    circle_name: str = Field(description="The circle's name when it happened")
    removed_at: datetime


class CircleBlockExport(BaseModel):
    """The person blocked someone: only when, as who it was is the other person's data."""

    created_at: datetime


class CircleReportExport(BaseModel):
    """An open report the person made; not whom it was about, as that is the other person's data."""

    circle_name: str
    reason: str = Field(description="`harassment`, `hate`, `sexual_content`, `spam` or `other`")
    created_at: datetime


class CommunityExport(BaseModel):
    """The person's points, ranking snapshots, the days they were counted in, their cheers and circles."""

    user_id: UUID
    score: ScoreExport | None = Field(description="Null if they never logged anything")
    score_events: list[ScoreEventExport]
    counted_in: list[CountedInExport]
    cheers: list[CheerExport]
    leaderboard_snapshots: list[SnapshotEntryExport]
    circles: list[CircleExport] = Field(default_factory=list)
    circle_removals: list[CircleRemovalExport] = Field(default_factory=list)
    circle_blocks: list[CircleBlockExport] = Field(default_factory=list)
    circle_reports: list[CircleReportExport] = Field(default_factory=list)


class CheersReceived(BaseModel):
    """Cheers for one activity the caller logged on one UTC day. Counts only, never who."""

    day: date = Field(description="The UTC day the caller logged the activity")
    activity_id: UUID
    title: str | None = Field(description="The activity's title; null when it's no longer listed")
    category: str | None = Field(description="Its category; null when it's no longer listed")
    cheers: int = Field(description="Different other people who cheered this activity that day (always > 0)")


class CheersReceivedPage(Page[CheersReceived]):
    """Cheers the caller's logs received, newest day first; only days and activities with cheers.
    `total` counts those items; `cheers` and `people` add up the whole window."""

    days: int = Field(description="The window in UTC days, today included (the `days` asked for)")
    since: date = Field(description="First UTC day of the window")
    cheers: int = Field(description="All cheers received over the window (one per person, activity and day)")
    people: int = Field(description="Different people who cheered any of them over the window")
