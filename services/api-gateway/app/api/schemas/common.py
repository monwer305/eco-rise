"""Types shared by several areas' schemas."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, WithJsonSchema

from eco_common.enums import ImpactMetric as SharedImpactMetric

# Downstream uses pydantic's EmailStr; the gateway doesn't validate, so it only documents the format.
Email = Annotated[str, WithJsonSchema({"type": "string", "format": "email"})]


class Message(BaseModel):
    """A short confirmation for people, e.g. "Profile updated"."""

    message: str


class Visibility(StrEnum):
    """How a person appears to others. Everyone is counted in the shared numbers either way;
    `anonymous` (the default): never named; `public`: may be shown by display name and picture."""

    ANONYMOUS = "anonymous"
    PUBLIC = "public"


class UserRole(StrEnum):
    """A person's role: `user`, or an administrator (`org_admin`, `super_admin`)."""

    USER = "user"
    ORG_ADMIN = "org_admin"
    SUPER_ADMIN = "super_admin"


class Period(StrEnum):
    """Which UTC days are counted: today, this week (since Monday), this month, or all time."""

    TODAY = "today"
    WEEK = "week"
    MONTH = "month"
    ALL = "all"


# The shared enum's members, under a user-facing description (its own docstring is internal).
ImpactMetric = StrEnum("ImpactMetric", {m.name: m.value for m in SharedImpactMetric})  # type: ignore[misc]
ImpactMetric.__doc__ = (
    "A real-world impact unit: kg CO₂-equivalent avoided, litres of water saved, kg of waste\n"
    "diverted, trees planted."
)
