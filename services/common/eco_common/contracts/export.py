"""Export the event models to JSON Schema, with one example per event (ADR 0010).

    python -m eco_common.contracts.export [--out DIR]   # default <repo>/contracts/events/

`make event-schemas` runs it. eco_common's tests fail when the committed files are stale.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from eco_common.contracts.events import (
    EVENT_MODELS,
    ActivityLoggedV1,
    ActivityLoggedV1Event,
    EventEnvelope,
)

# services/common/eco_common/contracts/export.py -> the repository root.
DEFAULT_OUT = Path(__file__).resolve().parents[4] / "contracts" / "events"

# One example per (event_type, schema_version) in EVENT_MODELS. Ids are made up.
EXAMPLES: dict[tuple[str, int], BaseModel] = {
    ("activity.logged", 1): ActivityLoggedV1Event(
        event_type="activity.logged",
        schema_version=1,
        event_id=UUID("0b9f3c1e-6a4d-4f0e-9d1a-3c2b1a0f9e8d"),
        occurred_at=dt.datetime(2026, 12, 23, 8, 30, tzinfo=dt.UTC),
        producer="activity-service",
        correlation_id="5f2a9c4e1b7d4e3a",
        data=ActivityLoggedV1(
            user_id=UUID("7d1e2f3a-4b5c-4d6e-8f90-a1b2c3d4e5f6"),
            activity_id=UUID("c3a1b2d4-e5f6-4a7b-8c9d-0e1f2a3b4c5d"),
            points=10,
            impact={"co2_kg": 0.8},
            done_at=dt.datetime(2026, 12, 23, 7, 45, tzinfo=dt.UTC),
        ),
    ),
}


def _dump(document: Any) -> str:
    # Keys keep the models' field order on purpose (readable diffs and examples). If a Pydantic
    # upgrade reorders them, the staleness test fails once: run `make event-schemas`.
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def render() -> dict[str, str]:
    """File name -> content of every file under contracts/events/."""
    files = {"envelope.schema.json": _dump(EventEnvelope.model_json_schema())}
    for (event_type, version), model in EVENT_MODELS.items():
        stem = f"{event_type}.v{version}"
        files[f"{stem}.schema.json"] = _dump(model.model_json_schema())
        files[f"{stem}.example.json"] = _dump(EXAMPLES[(event_type, version)].model_dump(mode="json"))
    return files


def _generated(out: Path) -> list[Path]:
    return sorted([*out.glob("*.schema.json"), *out.glob("*.example.json")])


def stale_files(out: Path) -> list[str]:
    """Names of files that are missing, different, or no longer generated."""
    expected = render()
    stale = [n for n, text in expected.items() if not (out / n).is_file() or (out / n).read_text(newline="\n") != text]
    stale += [p.name for p in _generated(out) if p.name not in expected]
    return stale


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    for old in _generated(args.out):  # drops files of events no longer generated
        old.unlink()
    for name, text in render().items():
        (args.out / name).write_text(text, newline="\n")  # LF on Windows too
    return 0


if __name__ == "__main__":
    sys.exit(main())
