"""The countable noun of a catalogue activity: "38 of 100 bike rides" instead of "38 of 100 times".

activity-service stores it with the activity; community-service copies it into a circle's challenge.
Admins write the words as they appear mid-sentence, so their case is never changed.

``ActivityNoun`` is for reading: stored nouns are checked again in every answer, so making it stricter
turns old rows into errors. New rules go in ``NewActivityNoun``, for writing in the catalogue.
"""

from __future__ import annotations

import unicodedata
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from eco_common.names import visible_name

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


NewNounWord = Annotated[NounWord, AfterValidator(visible_name)]  # not one that shows as blank


class NewActivityNoun(ActivityNoun):
    """A noun as an admin writes it."""

    one: NewNounWord
    many: NewNounWord
