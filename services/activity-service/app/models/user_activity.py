"""User activity submission model."""

from __future__ import annotations

import uuid

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Index, text
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship

from app.models.base import Base, utcnow


class UserActivity(Base):
    __tablename__ = "user_activities"
    __table_args__ = (
        Index("ix_user_activities_user_id", "user_id"),
        Index("ix_user_activities_activity_id", "activity_id"),
        Index("ix_user_activities_user_activity_created", "user_id", "activity_id", "created_at"),
        Index(
            "uq_user_activities_user_idempotency_key",
            "user_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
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
    idempotency_key = Column(String(255), nullable=True)  # Idempotency-Key header, unique per user
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    # When it was actually done, as far as the client told us; null = unknown, never "at created_at".
    done_at = Column(DateTime(timezone=True), nullable=True)

    activity = relationship("Activity", backref="submissions")
