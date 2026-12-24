"""`activity.logged` v1: a person logged an activity (ADR 0005, ADR 0010).

Models only: no logic, no settings. Breaking changes need a v2 next to this one.
"""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from eco_common.contracts.events.envelope import EventEnvelope

ACTIVITY_LOGGED = "activity.logged"
# The routing key of the flat body this event replaces (ADR 0010, "Migrating today's event").
LEGACY_ACTIVITY_COMPLETED = "activity.completed"

# strict: a bool or a numeric string is not an amount (an int is).
ImpactAmount = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]


class ActivityLoggedV1(BaseModel):
    """The `data` of `activity.logged` v1.

    It is also the subset of the legacy flat `activity.completed` body every consumer reads, so
    that body validates as this model (its other fields are ignored). That holds for bodies from
    the current producer only: older ones may lack `activity_id`, so during the migration a
    consumer keeps its own lenient legacy parser (leaderboard's `parse_message`) for flat bodies.
    """

    model_config = ConfigDict(extra="ignore", frozen=True)

    user_id: UUID = Field(description="Who logged it (personal data)")
    activity_id: UUID = Field(description="Catalogue activity that was logged")
    points: StrictInt = Field(ge=0, description="Points awarded; 0 still counts in the shared totals")
    impact: dict[str, ImpactAmount] = Field(
        default_factory=dict,
        description=(
            "Impact of this one log per eco_common.enums.ImpactMetric (co2_kg, water_l, "
            "waste_kg, trees); consumers ignore metrics they don't know"
        ),
    )


class ActivityLoggedV1Event(EventEnvelope):
    """The full `activity.logged` v1 message. `event_id` is the submission id."""

    event_type: Literal["activity.logged"]
    schema_version: Literal[1]
    data: ActivityLoggedV1
