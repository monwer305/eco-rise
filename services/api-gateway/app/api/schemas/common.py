"""Types shared by several areas' schemas."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, WithJsonSchema

# Downstream uses pydantic's EmailStr; the gateway doesn't validate, so it only documents the format.
Email = Annotated[str, WithJsonSchema({"type": "string", "format": "email"})]


class Message(BaseModel):
    """A short confirmation for people, e.g. "Profile updated"."""

    message: str


class Period(StrEnum):
    """Which UTC days are counted: today, this week (since Monday), this month, or all time."""

    TODAY = "today"
    WEEK = "week"
    MONTH = "month"
    ALL = "all"
