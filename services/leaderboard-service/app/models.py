from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import CheckConstraint, Column, Date, DateTime, Index, Integer, String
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
        CheckConstraint("points > 0", name="ck_score_events_points_positive"),
    )

    event_id = Column(UUID(as_uuid=True), primary_key=True)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    points = Column(Integer, nullable=False)
    source = Column(String(64), nullable=False)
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
