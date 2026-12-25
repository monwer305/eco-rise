"""Pydantic models for activity catalogue endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, HttpUrl

from eco_common.nouns import ActivityNoun, NewActivityNoun


class ActivityBase(BaseModel):
    title: str
    description: str | None = None
    category: str
    points: int
    image_url: HttpUrl | None = None
    metadata_schema: dict[str, Any] | None = None
    scoring_rule: dict[str, Any] | None = None
    # Real-world impact of one log, per metric (co2_kg, water_l, waste_kg, trees): a number per
    # log, or {"per": "<attribute>", "amount": <per unit>}. See app/services/impact.py.
    impact: dict[str, Any] | None = None
    # What its logs are called when counted ("38 of 100 bike rides"); None: "times"
    noun: ActivityNoun | None = None
    # Light limits; None means no limit. See app/services/limits.py.
    daily_limit: int | None = Field(default=None, ge=1, le=1000)
    cooldown_seconds: int | None = Field(default=None, ge=0, le=604800)


class ActivityCreate(ActivityBase):
    points: int = Field(ge=0)
    noun: NewActivityNoun | None = None


class ActivityUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    category: str | None = None
    points: int | None = Field(default=None, ge=0)
    image_url: HttpUrl | None = None
    is_active: bool | None = None
    metadata_schema: dict[str, Any] | None = None
    scoring_rule: dict[str, Any] | None = None
    impact: dict[str, Any] | None = None
    noun: NewActivityNoun | None = None  # left out: kept; null: cleared
    daily_limit: int | None = Field(default=None, ge=1, le=1000)
    cooldown_seconds: int | None = Field(default=None, ge=0, le=604800)


class ActivityOut(ActivityBase):
    id: UUID
    is_active: bool
    created_at: datetime
    updated_at: datetime
    metadata_schema: dict[str, Any] | None = None
    scoring_rule: dict[str, Any] | None = None

    class Config:
        from_attributes = True
