"""User activity submission model."""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, UniqueConstraint, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.models.base import Base


class UserActivity(Base):
    __tablename__ = "user_activities"
    __table_args__ = (
        UniqueConstraint("user_id", "activity_id", name="uq_user_activity_once"),
        Index("ix_user_activities_user_id", "user_id"),
        Index("ix_user_activities_activity_id", "activity_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    activity_id = Column(
        UUID(as_uuid=True), ForeignKey("activities.id", ondelete="CASCADE"), nullable=False
    )
    proof_url = Column(String, nullable=True)
    notes = Column(String, nullable=True)
    earned_points = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow, nullable=False)

    activity = relationship("Activity", backref="submissions")
