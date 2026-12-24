"""The envelope every event travels in (ADR 0010). Models only: no logic, no settings."""

from __future__ import annotations

import datetime as dt
from typing import Any
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

# An event type is "<entity>.<past-tense verb>", lower case: it is also the routing key.
EVENT_TYPE_PATTERN = r"^[a-z][a-z_]*(\.[a-z][a-z_]*)+$"


class EventEnvelope(BaseModel):
    """`{event_id, event_type, schema_version, occurred_at, producer, correlation_id, data}`.

    Unknown fields are ignored, at the top level and in `data` (ADR 0010: adding an optional
    field is not breaking). During the migration's step 2 the old flat fields sit next to these.
    """

    model_config = ConfigDict(extra="ignore", frozen=True)

    event_id: UUID = Field(description="Stable and unique per fact; also the AMQP message_id")
    event_type: str = Field(pattern=EVENT_TYPE_PATTERN, description="Also the routing key")
    schema_version: int = Field(ge=1, description="Version of `data` for this type")
    occurred_at: AwareDatetime = Field(description="When the fact happened, RFC 3339 in UTC")
    producer: str = Field(
        min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9-]*$", description="Sending service"
    )
    correlation_id: str | None = Field(
        default=None, max_length=128, description="Request id that caused the event, if any"
    )
    data: dict[str, Any] = Field(description="The event's payload, per its type and version")

    @field_validator("schema_version", mode="before")
    @classmethod
    def _integer_only(cls, value: Any) -> Any:
        # Subclasses narrow the version to a Literal, which would take True or 1.0 for 1.
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("schema_version must be an integer")
        return value

    @field_validator("occurred_at")
    @classmethod
    def _to_utc(cls, value: dt.datetime) -> dt.datetime:
        return value.astimezone(dt.UTC)
