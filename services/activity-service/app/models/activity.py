"""Activity catalogue model."""

from __future__ import annotations

import datetime as dt
import uuid
from enum import Enum

from sqlalchemy import Boolean, Column, DateTime, Integer, String, Index, func, JSON
from sqlalchemy.dialects.postgresql import UUID, JSONB

from app.models.base import Base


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
    metadata_schema = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)
    scoring_rule = Column(JSON().with_variant(JSONB, "postgresql"), nullable=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime,
        default=dt.datetime.utcnow,
        onupdate=dt.datetime.utcnow,
        nullable=False,
    )

    __table_args__ = (
        Index("ix_activities_category", "category"),
        Index("ix_activities_created_by", "created_by"),
        Index("ix_activities_updated_by", "updated_by"),
        Index("uq_activities_title_lower", func.lower(title), unique=True),
    )
