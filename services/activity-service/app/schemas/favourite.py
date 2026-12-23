"""Favourite activities: a person's own ordered shortcuts (PUT/GET /activities/my/favourites)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.activity import ActivityOut

MAX_FAVOURITES = 12


class FavouritesUpdate(BaseModel):
    """The whole new list, in order (replaces the old one; ``[]`` clears it)."""

    model_config = ConfigDict(extra="forbid")

    activity_ids: list[UUID] = Field(max_length=MAX_FAVOURITES)

    @field_validator("activity_ids")
    @classmethod
    def _no_duplicates(cls, ids: list[UUID]) -> list[UUID]:
        if len(set(ids)) != len(ids):
            raise ValueError("each activity can be a favourite only once")
        return ids


class Favourites(BaseModel):
    """The caller's favourites, in their order; activities no longer listed are left out."""

    items: list[ActivityOut]


class FavouriteExport(BaseModel):
    """One favourite in a data export (also those whose activity is no longer listed)."""

    activity_id: UUID
    activity_title: str | None
    position: int
    created_at: datetime
