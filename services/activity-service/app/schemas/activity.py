"""Pydantic models for activity catalogue endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, HttpUrl


class ActivityBase(BaseModel):
    title: str
    description: str | None = None
    category: str
    points: int
    image_url: HttpUrl | None = None
    metadata_schema: dict[str, Any] | None = None
    scoring_rule: dict[str, Any] | None = None


class ActivityCreate(ActivityBase):
    pass


class ActivityUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    category: str | None = None
    points: int | None = None
    image_url: HttpUrl | None = None
    is_active: bool | None = None
    metadata_schema: dict[str, Any] | None = None
    scoring_rule: dict[str, Any] | None = None


class ActivityOut(ActivityBase):
    id: UUID
    is_active: bool
    created_at: datetime
    updated_at: datetime
    metadata_schema: dict[str, Any] | None = None
    scoring_rule: dict[str, Any] | None = None

    class Config:
        from_attributes = True
