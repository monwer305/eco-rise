"""Schemas for user activity submissions."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, HttpUrl


class UserActivityCreate(BaseModel):
    activity_id: UUID
    proof_url: HttpUrl | None = None
    notes: str | None = None
    attributes: dict[str, Any] | None = None


class UserActivityOut(BaseModel):
    id: UUID
    user_id: UUID
    activity_id: UUID
    earned_points: int | None
    impact: dict[str, float] | None = None  # what this log added, e.g. {"co2_kg": 2.52}
    proof_url: HttpUrl | None
    notes: str | None
    created_at: datetime
    attributes: dict[str, Any] | None = None

    class Config:
        from_attributes = True


class UserStats(BaseModel):
    total_points: int
    total_logs: int
    impact: dict[str, float] = {}  # everything this person's logs added up to, per metric
