from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class CircleExport(BaseModel):
    """A circle the person is in, as kept about them: nothing about the other members."""

    name: str
    role: str
    joined_at: datetime
    consent_version: int
    consented_at: datetime
