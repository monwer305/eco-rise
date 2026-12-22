"""User activity submission model."""

from __future__ import annotations

import uuid

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Index
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship

from app.models.base import Base, utcnow


class UserActivity(Base):
    __tablename__ = "user_activities"
    __table_args__ = (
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
    impact = Column(JSONB, nullable=True)  # computed when logged (app/services/impact.py)
    attributes = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    activity = relationship("Activity", backref="submissions")
