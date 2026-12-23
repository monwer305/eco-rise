"""Bodies the gateway builds itself: /me/summary, /me/export and health."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.api.schemas.activities import ActivitiesExport, MyStats
from app.api.schemas.auth import ProfileExport, User
from app.api.schemas.community import CommunityExport, MyRank

ServiceState = Literal["ok", "unavailable"]


class Summary(BaseModel):
    """Profile, stats and rank in one call. Stats and rank are null when they can't be loaded just now."""

    profile: User
    activity_stats: MyStats | None
    leaderboard: MyRank | None = Field(description="Null when unavailable (then named in `unavailable`) or not ranked yet")
    unavailable: list[Literal["activity_stats", "leaderboard"]] = Field(description="Parts that couldn't be loaded")


class Export(BaseModel):
    """Everything EcoRise keeps about the caller."""

    exported_at: datetime
    profile: ProfileExport
    activities: ActivitiesExport
    community: CommunityExport


class Health(BaseModel):
    # Was documented as a string map; stays one, so clients built against it keep working.
    model_config = ConfigDict(json_schema_extra={"additionalProperties": {"type": "string"}})

    status: Literal["ok"]


class ReadinessServices(BaseModel):
    auth: ServiceState
    activity: ServiceState
    leaderboard: ServiceState


class Readiness(BaseModel):
    """`ok` when every part of the system answers its health check, else `degraded` (with a 503)."""

    status: Literal["ok", "degraded"]
    services: ReadinessServices
