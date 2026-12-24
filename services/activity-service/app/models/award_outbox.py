"""Awards waiting to be delivered to the leaderboard (transactional outbox)."""

from __future__ import annotations

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.models.base import Base, utcnow


class AwardOutbox(Base):
    __tablename__ = "award_outbox"
    __table_args__ = (
        Index("ix_award_outbox_next_attempt_at", "next_attempt_at"),
        CheckConstraint("points >= 0", name="ck_award_outbox_points_non_negative"),
        CheckConstraint(
            "char_length(correlation_id) <= 128", name="ck_award_outbox_correlation_id_length"
        ),
    )

    # One award per submission; also the event id the leaderboard deduplicates on.
    submission_id = Column(
        UUID(as_uuid=True),
        ForeignKey("user_activities.id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id = Column(UUID(as_uuid=True), nullable=False)
    activity_id = Column(UUID(as_uuid=True), nullable=False)
    points = Column(Integer, nullable=False)
    impact = Column(JSONB, nullable=True)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    attempts = Column(Integer, nullable=False, default=0)
    next_attempt_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_error = Column(Text, nullable=True)
    # The request id of the submission (null outside a request); sent as the envelope's correlation_id.
    correlation_id = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
