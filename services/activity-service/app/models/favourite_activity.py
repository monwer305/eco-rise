"""A person's favourite activities, in their own order (PUT /activities/my/favourites)."""

from __future__ import annotations

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, PrimaryKeyConstraint, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID

from app.models.base import Base, utcnow


class FavouriteActivity(Base):
    __tablename__ = "favourite_activities"
    __table_args__ = (
        PrimaryKeyConstraint("user_id", "activity_id", name="pk_favourite_activities"),
        UniqueConstraint("user_id", "position", name="uq_favourite_activities_user_position"),
        CheckConstraint("position >= 0", name="ck_favourite_activities_position"),
        Index("ix_favourite_activities_activity_id", "activity_id"),
    )

    user_id = Column(UUID(as_uuid=True), nullable=False)
    activity_id = Column(
        UUID(as_uuid=True),
        ForeignKey("activities.id", ondelete="CASCADE", name="fk_favourite_activities_activity_id"),
        nullable=False,
    )
    position = Column(Integer, nullable=False)  # 0 first
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
