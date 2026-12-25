"""The countable noun of a catalogue activity: "38 of 100 bike rides" instead of "38 of 100 times".

activity-service stores it with the activity; community-service copies it into a circle's challenge.
Admins write the words as they appear mid-sentence, so their case is never changed.
"""

from __future__ import annotations

import unicodedata
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

MAX_NOUN_LENGTH = 40


def _one_plain_line(value: str) -> str:
    # Cc control (line breaks too), Cf format (zero-width, bidi overrides), Zl/Zp line and paragraph breaks
    if any(unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp") for ch in value):
        raise ValueError("can't contain line breaks, control or invisible characters")
    return value


NounWord = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_NOUN_LENGTH),
    AfterValidator(_one_plain_line),
]


class ActivityNoun(BaseModel):
    """What one log, and several, are called mid-sentence."""

    model_config = ConfigDict(extra="forbid")

    one: NounWord = Field(description="After 1, e.g. `bike ride`")
    many: NounWord = Field(description="After any other number, e.g. `bike rides`")
