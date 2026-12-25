"""Event contracts (ADR 0010): models, committed schemas and examples, legacy bodies."""

from __future__ import annotations

import copy
import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from eco_common.contracts.events import (
    EVENT_MODELS,
    ActivityLoggedV1,
    ActivityLoggedV1Event,
    EventEnvelope,
)
from eco_common.contracts.export import DEFAULT_OUT, main, render, stale_files

EVENT_ID = "0b9f3c1e-6a4d-4f0e-9d1a-3c2b1a0f9e8d"
USER_ID = "7d1e2f3a-4b5c-4d6e-8f90-a1b2c3d4e5f6"
ACTIVITY_ID = "c3a1b2d4-e5f6-4a7b-8c9d-0e1f2a3b4c5d"

# What activity-service published before ADR 0010 step 2 (still next to the envelope until step 3) ...
LEGACY_RABBITMQ_BODY = {
    "event": "activity.completed",
    "event_id": EVENT_ID,
    "user_id": USER_ID,
    "activity_id": ACTIVITY_ID,
    "points": 10,
    "impact": {"co2_kg": 0.8},
    "timestamp": "2026-12-23T08:30:00+00:00",
}
# ... and what it posts to the HTTP fallback (leaderboard_client), frozen by ADR 0010.
LEGACY_HTTP_BODY = {
    "event_id": EVENT_ID,
    "user_id": USER_ID,
    "activity_id": ACTIVITY_ID,
    "points": 0,
    "impact": {},
    "occurred_at": "2026-12-23T08:30:00+00:00",
    "source": "activity_service",
}


def _example(name: str = "activity.logged.v1") -> dict[str, Any]:
    return json.loads((DEFAULT_OUT / f"{name}.example.json").read_text())


def _schema(name: str) -> dict[str, Any]:
    return json.loads((DEFAULT_OUT / f"{name}.schema.json").read_text())


def test_committed_files_match_the_models() -> None:
    # Fails when a model changed without `make event-schemas` (or a file was edited by hand).
    assert stale_files(DEFAULT_OUT) == []


@pytest.mark.parametrize(("event_type", "version"), sorted(EVENT_MODELS))
def test_every_event_has_a_schema_and_an_example_that_validates(event_type: str, version: int) -> None:
    name = f"{event_type}.v{version}"
    example = _example(name)
    Draft202012Validator(_schema(name)).validate(example)
    Draft202012Validator(_schema("envelope")).validate(example)
    event = EVENT_MODELS[(event_type, version)].model_validate(example)
    assert (event.event_type, event.schema_version) == (event_type, version)


def test_round_trip() -> None:
    event = ActivityLoggedV1Event.model_validate(_example())
    wire = event.model_dump_json()
    assert ActivityLoggedV1Event.model_validate_json(wire) == event
    assert json.loads(wire) == _example()
    assert json.loads(wire)["occurred_at"] == "2026-12-23T08:30:00Z"
    # A typed event is also a valid generic envelope (what a router or an inbox would read).
    assert EventEnvelope.model_validate(_example()).data == _example()["data"]


def test_unknown_fields_are_ignored_at_both_levels() -> None:
    body = _example()
    body["trace"] = "x"
    body["data"] |= {"place": "park", "impact": {"co2_kg": 0.8, "plastic_kg": 1}}
    event = ActivityLoggedV1Event.model_validate(body)
    assert "place" not in event.data.model_dump()
    # Unknown metrics pass the contract; consumers drop them (ADR 0005).
    assert event.data.impact == {"co2_kg": 0.8, "plastic_kg": 1.0}


def test_occurred_at_is_normalised_to_utc_and_must_have_a_zone() -> None:
    body = _example() | {"occurred_at": "2026-12-23T10:30:00+02:00"}
    assert ActivityLoggedV1Event.model_validate(body).occurred_at == dt.datetime(2026, 12, 23, 8, 30, tzinfo=dt.UTC)
    with pytest.raises(ValidationError):
        ActivityLoggedV1Event.model_validate(_example() | {"occurred_at": "2026-12-23T08:30:00"})


def test_impact_and_correlation_id_are_optional() -> None:
    body = _example()
    del body["correlation_id"], body["data"]["impact"]
    event = ActivityLoggedV1Event.model_validate(body)
    assert event.correlation_id is None and event.data.impact == {}


def test_done_at_is_optional_nullable_and_normalised_to_utc() -> None:
    body = _example()
    body["data"]["done_at"] = "2026-12-23T09:45:00+02:00"
    done_at = ActivityLoggedV1Event.model_validate(body).data.done_at
    assert done_at == dt.datetime(2026, 12, 23, 7, 45, tzinfo=dt.UTC) and done_at.tzinfo == dt.UTC
    body["data"]["done_at"] = None
    assert ActivityLoggedV1Event.model_validate(body).data.done_at is None
    Draft202012Validator(_schema("activity.logged.v1")).validate(body)
    del body["data"]["done_at"]  # an older producer
    assert ActivityLoggedV1Event.model_validate(body).data.done_at is None
    Draft202012Validator(_schema("activity.logged.v1")).validate(body)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("event_type",), "activity.completed"),
        (("schema_version",), 2),
        (("schema_version",), True),
        (("schema_version",), 1.0),
        (("schema_version",), "1"),
        (("event_id",), "not-a-uuid"),
        (("producer",), "Activity Service"),
        (("producer",), ""),
        (("data", "points"), -1),
        (("data", "points"), True),
        (("data", "points"), "10"),
        (("data", "user_id"), None),
        (("data", "impact"), {"co2_kg": -0.1}),
        (("data", "impact"), {"co2_kg": True}),
        (("data", "impact"), {"co2_kg": "1"}),
        (("data", "impact"), {"co2_kg": float("inf")}),
        (("data", "done_at"), "2026-12-23T07:45:00"),  # no zone
    ],
)
def test_invalid_messages_are_rejected(path: tuple[str, ...], value: Any) -> None:
    body = copy.deepcopy(_example())
    target = body
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(ValidationError):
        ActivityLoggedV1Event.model_validate(body)


@pytest.mark.parametrize("field", ["event_id", "event_type", "schema_version", "occurred_at", "producer", "data"])
def test_required_envelope_fields(field: str) -> None:
    body = _example()
    del body[field]
    with pytest.raises(ValidationError):
        ActivityLoggedV1Event.model_validate(body)
    assert field in _schema("activity.logged.v1")["required"]


@pytest.mark.parametrize("body", [LEGACY_RABBITMQ_BODY, LEGACY_HTTP_BODY], ids=["rabbitmq", "http"])
def test_legacy_flat_body_parses_as_the_v1_payload(body: dict[str, Any]) -> None:
    # Migration step 1: the consumer still reads the flat body; its fields are v1's `data`.
    data = ActivityLoggedV1.model_validate(body)
    assert (str(data.user_id), str(data.activity_id)) == (USER_ID, ACTIVITY_ID)
    assert data.points == body["points"]
    # A flat body is not an envelope, so a consumer can tell the two apart.
    with pytest.raises(ValidationError):
        EventEnvelope.model_validate(body)


def test_pre_adr_0005_flat_body_is_not_v1_so_consumers_keep_their_legacy_parser() -> None:
    old = {k: v for k, v in LEGACY_RABBITMQ_BODY.items() if k not in ("activity_id", "impact")}
    with pytest.raises(ValidationError):
        ActivityLoggedV1.model_validate(old)


def test_step_two_body_with_flat_fields_alongside_is_a_valid_envelope() -> None:
    # Migration step 2: the producer keeps the old flat fields at the top level for one release.
    body = _example() | {k: v for k, v in LEGACY_RABBITMQ_BODY.items() if k != "event_id"}
    event = ActivityLoggedV1Event.model_validate(body)
    assert event.data.points == 10
    assert ActivityLoggedV1.model_validate(body).points == 10  # an old flat reader still works


def test_export_detects_and_fixes_stale_and_extra_files(tmp_path: Path) -> None:
    assert main(["--out", str(tmp_path)]) == 0 and stale_files(tmp_path) == []
    (tmp_path / "activity.logged.v1.example.json").write_text("{}\n")
    (tmp_path / "gone.v1.schema.json").write_text("{}\n")
    (tmp_path / "notes.json").write_text("{}\n")  # not ours: neither reported nor deleted
    assert stale_files(tmp_path) == ["activity.logged.v1.example.json", "gone.v1.schema.json"]
    assert main(["--out", str(tmp_path)]) == 0 and stale_files(tmp_path) == []
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted([*render(), "notes.json"])
