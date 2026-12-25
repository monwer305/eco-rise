"""Schemas for user activity submissions."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, HttpUrl, StrictInt

from app.schemas.favourite import FavouriteExport


MAX_NOTES_LENGTH = 500
MAX_DONE_SECONDS_AGO = 35 * 24 * 60 * 60  # 35 days


class UserActivityCreate(BaseModel):
    activity_id: UUID
    proof_url: HttpUrl | None = None
    notes: str | None = Field(default=None, max_length=MAX_NOTES_LENGTH)
    attributes: dict[str, Any] | None = None
    # How long before this request it was done. Absent (or null) = unknown, never "now".
    done_seconds_ago: StrictInt | None = Field(default=None, ge=0, le=MAX_DONE_SECONDS_AGO)


class SubmissionOut(BaseModel):
    """A log as the admin list shows it: without done_at, which only its person sees."""

    id: UUID
    user_id: UUID
    activity_id: UUID
    earned_points: int | None
    impact: dict[str, float] | None = None  # what this log added, e.g. {"co2_kg": 2.52}
    proof_url: HttpUrl | None
    notes: str | None
    created_at: datetime
    attributes: dict[str, Any] | None = None

    class Config:
        from_attributes = True


class UserActivityOut(SubmissionOut):
    done_at: datetime | None = None  # when it was done; null when the client didn't say


class MyDayForActivity(BaseModel):
    """The caller's own logs of one activity on one UTC day, the new one included."""

    day: date
    logs: int
    impact: dict[str, float] = {}


class LoggedActivityOut(UserActivityOut):
    """The new log (POST /log), with the caller's whole day for that activity."""

    today: MyDayForActivity


class UserStats(BaseModel):
    total_points: int
    total_logs: int
    impact: dict[str, float] = {}  # everything this person's logs added up to, per metric


class SubmissionExport(UserActivityOut):
    """One log in a data export: everything stored about it, with the activity's title."""

    activity_title: str | None = None
    idempotency_key: str | None = None


class ActivitiesExport(BaseModel):
    """Everything this service keeps about one person (data export, GDPR). Not paginated."""

    submissions: list[SubmissionExport]
    stats: UserStats
    # Every favourite, in order, those whose activity is inactive too.
    favourites: list[FavouriteExport] = []
