"""Write the gateway's OpenAPI spec to openapi.json, or check that it is up to date.

    poetry run python scripts/openapi.py          # regenerate (make openapi)
    poetry run python scripts/openapi.py --check  # exit 1 if openapi.json is stale

openapi.json is the public API contract the web and mobile apps are built against. It is
committed so every change to it shows up in review, and CI fails a pull request whose changes
to it are breaking (oasdiff).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = ROOT / "openapi.json"


def render() -> str:
    sys.path.insert(0, str(ROOT))
    from app.main import create_app  # pylint: disable=import-outside-toplevel

    return json.dumps(create_app().openapi(), indent=2, sort_keys=True) + "\n"


def main(argv: list[str]) -> int:
    spec = render()
    if "--check" in argv:
        if not SPEC_PATH.exists() or SPEC_PATH.read_text() != spec:
            print("openapi.json is out of date: run `make openapi` and commit it.", file=sys.stderr)
            return 1
        return 0
    SPEC_PATH.write_text(spec)
    print(f"wrote {SPEC_PATH.relative_to(ROOT.parent.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
