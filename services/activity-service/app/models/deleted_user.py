"""A deleted account (ADR 0007): nothing more can be logged or saved for its id."""

from __future__ import annotations

from sqlalchemy import Column, DateTime
from sqlalchemy.dialects.postgresql import UUID

from app.models.base import Base, utcnow


class DeletedUser(Base):
    __tablename__ = "deleted_users"

    user_id = Column(UUID(as_uuid=True), primary_key=True)
    deleted_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
