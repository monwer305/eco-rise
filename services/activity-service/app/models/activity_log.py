"""Audit log for activity submissions."""

from __future__ import annotations

import datetime as dt
import uuid
from enum import Enum

from sqlalchemy import Column, DateTime, Enum as SAEnum, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID

from app.models.base import Base


class LogAction(str, Enum):
    CREATED = "CREATED"
    UPDATED = "UPDATED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class ActivityLog(Base):
    __tablename__ = "activity_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_activity_id = Column(
        UUID(as_uuid=True), ForeignKey("user_activities.id", ondelete="CASCADE"), nullable=False
    )
    action = Column(SAEnum(LogAction, name="logaction"), nullable=False)
    actor_id = Column(UUID(as_uuid=True), nullable=False)
    comment = Column(String, nullable=True)
    timestamp = Column(DateTime, default=dt.datetime.utcnow, nullable=False)
