from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import CheckConstraint, Column, Date, DateTime, Index, Integer, Numeric, PrimaryKeyConstraint, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import declarative_base

Base = declarative_base()


def utcnow() -> dt.datetime:
    """Timezone-aware 'now' for timestamptz columns."""
    return dt.datetime.now(dt.UTC)


def month_start(moment: dt.datetime) -> dt.date:
    """First day of the (UTC) month containing ``moment``."""
    return moment.astimezone(dt.UTC).date().replace(day=1)


class UserScore(Base):
    """Running totals per user.

    ``monthly_points`` belongs to the month in ``monthly_period``. When a user's period is not
    the current month, they have no monthly points yet; the first award of a new month resets
    the counter (see ``services.leaderboard.record_score_event``).
    """

    __tablename__ = "user_scores"
    __table_args__ = (
        Index("ix_user_scores_total_points", "total_points"),
        Index("ix_user_scores_monthly", "monthly_period", "monthly_points"),
        CheckConstraint(
            "total_points >= 0 AND monthly_points >= 0",
            name="ck_user_scores_points_non_negative",
        ),
    )

    user_id = Column(UUID(as_uuid=True), primary_key=True)
    total_points = Column(Integer, nullable=False, default=0)
    monthly_points = Column(Integer, nullable=False, default=0)
    monthly_period = Column(Date, nullable=False)
    last_updated = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class ScoreEvent(Base):
    """Every award applied, once. The primary key makes redelivered events a no-op."""

    __tablename__ = "score_events"
    __table_args__ = (
        Index("ix_score_events_user_id", "user_id"),
        Index("ix_score_events_occurred_at", "occurred_at"),
        CheckConstraint("points >= 0", name="ck_score_events_points_non_negative"),
    )

    event_id = Column(UUID(as_uuid=True), primary_key=True)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    points = Column(Integer, nullable=False)
    source = Column(String(64), nullable=False)
    activity_id = Column(UUID(as_uuid=True), nullable=True)
    impact = Column(JSONB, nullable=True)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    received_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class LeaderboardSnapshot(Base):
    __tablename__ = "leaderboard_snapshots"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    period_start = Column(Date, nullable=True)
    period_end = Column(Date, nullable=True)
    snapshot_type = Column(String(32), nullable=False)
    data = Column(JSONB, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class ActivityDailyTotal(Base):
    """Logs and impact per activity per UTC day: the shared "together" counters."""

    __tablename__ = "activity_daily_totals"
    __table_args__ = (
        PrimaryKeyConstraint("day", "activity_id", name="activity_daily_totals_pkey"),
        CheckConstraint(
            "logs >= 0 AND co2_kg >= 0 AND water_l >= 0 AND waste_kg >= 0 AND trees >= 0",
            name="ck_activity_daily_totals_non_negative",
        ),
    )

    day = Column(Date, nullable=False)
    activity_id = Column(UUID(as_uuid=True), nullable=False)
    logs = Column(Integer, nullable=False, default=0)
    # One column per eco_common ImpactMetric
    co2_kg = Column(Numeric(16, 3), nullable=False, default=0)
    water_l = Column(Numeric(16, 3), nullable=False, default=0)
    waste_kg = Column(Numeric(16, 3), nullable=False, default=0)
    trees = Column(Numeric(16, 3), nullable=False, default=0)


class ActivityDailyPerson(Base):
    """Who did which activity on which day, once: lets counters count people, not logs."""

    __tablename__ = "activity_daily_people"
    __table_args__ = (
        PrimaryKeyConstraint("day", "activity_id", "user_id", name="activity_daily_people_pkey"),
        Index("ix_activity_daily_people_activity_day", "activity_id", "day"),
        Index("ix_activity_daily_people_day_user", "day", "user_id"),
        Index("ix_activity_daily_people_user_id", "user_id"),
    )

    day = Column(Date, nullable=False)
    activity_id = Column(UUID(as_uuid=True), nullable=False)
    user_id = Column(UUID(as_uuid=True), nullable=False)


class ActivityDailyCheer(Base):
    """One person cheering everyone who did an activity on a day (once per day)."""

    __tablename__ = "activity_daily_cheers"
    __table_args__ = (
        PrimaryKeyConstraint("day", "activity_id", "user_id", name="activity_daily_cheers_pkey"),
        Index("ix_activity_daily_cheers_activity_day", "activity_id", "day"),
        Index("ix_activity_daily_cheers_user_id", "user_id"),
    )

    day = Column(Date, nullable=False)
    activity_id = Column(UUID(as_uuid=True), nullable=False)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class DeletedUser(Base):
    """A deleted account (ADR 0007): its score events are ignored and it can't cheer."""

    __tablename__ = "deleted_users"

    user_id = Column(UUID(as_uuid=True), primary_key=True)
    deleted_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class CommunityGoal(Base):
    """One shared target for everyone over a period of UTC days (both ends included). Progress
    is summed from activity_daily_totals on read, never stored. The migration also has
    ``ex_community_goals_no_overlap`` (an EXCLUDE on the date range): periods never overlap."""

    __tablename__ = "community_goals"
    __table_args__ = (
        Index("ix_community_goals_ends_on", "ends_on"),
        CheckConstraint("target > 0", name="ck_community_goals_target_positive"),
        CheckConstraint(
            "ends_on >= starts_on AND ends_on - starts_on < 366", name="ck_community_goals_dates"
        ),
        CheckConstraint(
            "metric IN ('co2_kg', 'water_l', 'waste_kg', 'trees')", name="ck_community_goals_metric"
        ),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title = Column(String(80), nullable=False)
    metric = Column(String(16), nullable=False)  # an eco_common ImpactMetric
    target = Column(Numeric(16, 3), nullable=False)
    starts_on = Column(Date, nullable=False)
    ends_on = Column(Date, nullable=False)
    created_by = Column(UUID(as_uuid=True), nullable=False)  # the admin; kept on deletion (ADR 0007)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
