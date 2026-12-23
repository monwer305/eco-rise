"""Leaderboard and community bodies (mirror leaderboard-service's ``app/schemas.py``)."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field

from eco_common.pagination import Page

from app.api.schemas.common import Period

_IMPACT = "Sum per metric: `co2_kg`, `water_l`, `waste_kg`, `trees`"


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
    logs: int
    impact: dict[str, float] = Field(description=_IMPACT)
    cheers: int = Field(description="Cheers given to the people who did it, over the period")


class ActivityTogether(Together):
    """The same counters for one activity."""

    activity_id: UUID
    others: int | None = Field(description='People other than the caller ("you and 213 others"); null without a token')
    cheered: bool | None = Field(description="Whether the caller cheered this activity today; null without a token")
    # Optional in the spec (added after /v1 was published), always sent by current services.
    others_logs: int | None = Field(
        default=None, description="Logs by everyone but the caller over the period; null without a token"
    )
    others_impact: dict[str, float] | None = Field(
        default=None,
        description="What everyone but the caller added up to over the period; null without a token",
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


class CommunityExport(BaseModel):
    """The person's points, ranking snapshots, the days they were counted in, and their cheers."""

    user_id: UUID
    score: ScoreExport | None = Field(description="Null if they never logged anything")
    score_events: list[ScoreEventExport]
    counted_in: list[CountedInExport]
    cheers: list[CheerExport]
    leaderboard_snapshots: list[SnapshotEntryExport]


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
