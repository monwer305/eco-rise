from __future__ import annotations

from datetime import datetime
from typing import List
from uuid import UUID

from pydantic import BaseModel, Field


class LeaderboardEntry(BaseModel):
    rank: int
    user_id: UUID
    total_points: int
    monthly_points: int


class LeaderboardResponse(BaseModel):
    results: List[LeaderboardEntry]
    total: int


class UserLeaderboardSummary(BaseModel):
    user_id: UUID
    rank_global: int | None = None
    rank_monthly: int | None = None
    total_points: int
    monthly_points: int


class ScoreUpdateRequest(BaseModel):
    # Idempotency key chosen by the producer (activity-service sends the submission id).
    event_id: UUID
    user_id: UUID
    points: int = Field(gt=0)
    occurred_at: datetime | None = None
    source: str = Field(default="activity_service", max_length=64)


class ScoreUpdateResponse(BaseModel):
    user_id: UUID
    new_total_points: int
    new_monthly_points: int
    last_updated: datetime
    applied: bool  # False when this event_id had already been applied


class RecalculateResponse(BaseModel):
    status: str = "rebuild started"
