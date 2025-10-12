from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import Column, Date, DateTime, Integer, String, JSON, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class UserScore(Base):
    __tablename__ = "user_scores"
    __table_args__ = (
        Index("ix_user_scores_total_points", "total_points"),
        Index("ix_user_scores_monthly_points", "monthly_points"),
    )

    user_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    total_points = Column(Integer, nullable=False, default=0)
    monthly_points = Column(Integer, nullable=False, default=0)
    last_updated = Column(
        DateTime,
        nullable=False,
        default=dt.datetime.utcnow,
        onupdate=dt.datetime.utcnow,
    )


class LeaderboardSnapshot(Base):
    __tablename__ = "leaderboard_snapshots"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    period_start = Column(Date, nullable=True)
    period_end = Column(Date, nullable=True)
    snapshot_type = Column(String(32), nullable=False)
    data = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, default=dt.datetime.utcnow)
