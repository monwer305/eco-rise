"""Pydantic models for activity catalogue endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, HttpUrl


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


class ActivityCreate(ActivityBase):
    points: int = Field(ge=0)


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


class ActivityOut(ActivityBase):
    id: UUID
    is_active: bool
    created_at: datetime
    updated_at: datetime
    metadata_schema: dict[str, Any] | None = None
    scoring_rule: dict[str, Any] | None = None

    class Config:
        from_attributes = True
