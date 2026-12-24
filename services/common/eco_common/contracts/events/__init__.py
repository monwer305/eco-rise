"""Event contracts (ADR 0010): the envelope and one model per event type and version.

The catalogue is `docs/events.md`; the exported JSON Schemas and examples are in the repository's
`contracts/events/` (`make event-schemas`).
"""

from __future__ import annotations

from eco_common.contracts.events.activity_logged import (
    ACTIVITY_LOGGED,
    LEGACY_ACTIVITY_COMPLETED,
    ActivityLoggedV1,
    ActivityLoggedV1Event,
)
from eco_common.contracts.events.envelope import EventEnvelope

# Every published (event_type, schema_version) and its full message model.
EVENT_MODELS: dict[tuple[str, int], type[EventEnvelope]] = {
    (ACTIVITY_LOGGED, 1): ActivityLoggedV1Event,
}

__all__ = [
    "ACTIVITY_LOGGED",
    "EVENT_MODELS",
    "LEGACY_ACTIVITY_COMPLETED",
    "ActivityLoggedV1",
    "ActivityLoggedV1Event",
    "EventEnvelope",
]
