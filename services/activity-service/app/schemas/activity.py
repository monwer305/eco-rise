"""Pydantic models for activity catalogue endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, HttpUrl


class ActivityBase(BaseModel):
    title: str
    description: Optional[str] = None
    category: str
    points: int
    image_url: Optional[HttpUrl] = None


class ActivityCreate(ActivityBase):
    pass


class ActivityUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None
    points: Optional[int] = None
    image_url: Optional[HttpUrl] = None
    is_active: Optional[bool] = None


class ActivityOut(ActivityBase):
    id: UUID
    is_active: bool
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True
