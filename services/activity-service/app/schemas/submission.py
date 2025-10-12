"""Schemas for user activity submissions."""

from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, HttpUrl


class UserActivityCreate(BaseModel):
    activity_id: UUID
    proof_url: Optional[HttpUrl] = None
    notes: Optional[str] = None


class UserActivityOut(BaseModel):
    id: UUID
    user_id: UUID
    activity_id: UUID
    earned_points: Optional[int]
    proof_url: Optional[HttpUrl]
    notes: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class UserStats(BaseModel):
    total_points: int
    total_logs: int
