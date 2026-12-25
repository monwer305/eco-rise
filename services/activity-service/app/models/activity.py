"""Activity catalogue model."""

from __future__ import annotations

import uuid
from enum import Enum

from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, Integer, String, Index, func
from sqlalchemy.dialects.postgresql import UUID, JSONB

from app.models.base import Base, utcnow


class ActivityCategory(str, Enum):
    RECYCLING = "RECYCLING"
    CLEANUP = "CLEANUP"
    ENERGY = "ENERGY"
    EDUCATION = "EDUCATION"
    OTHER = "OTHER"


class Activity(Base):
    __tablename__ = "activities"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title = Column(String(255), nullable=False)
    description = Column(String, nullable=True)
    category = Column(String(64), nullable=False, default=ActivityCategory.OTHER.value)
    points = Column(Integer, nullable=False, default=0)
    image_url = Column(String, nullable=True)
    created_by = Column(UUID(as_uuid=True), nullable=False)
    updated_by = Column(UUID(as_uuid=True), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    metadata_schema = Column(JSONB, nullable=True)
    scoring_rule = Column(JSONB, nullable=True)
    # Real-world impact of one log, per metric (app/services/impact.py)
    impact = Column(JSONB, nullable=True)
    # {"one", "many"}: what its logs are called when counted (eco_common/nouns.py)
    noun = Column(JSONB(none_as_null=True), nullable=True)
    # Light limits (app/services/limits.py); NULL means no limit
    daily_limit = Column(Integer, nullable=True)  # logs per person per UTC day
    cooldown_seconds = Column(Integer, nullable=True)  # minimum gap between one person's logs
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )

    __table_args__ = (
        Index("ix_activities_category", "category"),
        Index("ix_activities_created_by", "created_by"),
        Index("ix_activities_updated_by", "updated_by"),
        Index("uq_activities_title_lower", func.lower(title), unique=True),
        CheckConstraint("points >= 0", name="ck_activities_points_non_negative"),
        CheckConstraint(
            "daily_limit IS NULL OR daily_limit >= 1", name="ck_activities_daily_limit_positive"
        ),
        CheckConstraint(
            "cooldown_seconds IS NULL OR (cooldown_seconds >= 0 AND cooldown_seconds <= 604800)",
            name="ck_activities_cooldown_range",
        ),
    )
