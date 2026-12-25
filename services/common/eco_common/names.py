"""What a name people type may contain, before other people see it: a display name, a circle's name.

Any script and emoji. Trim it and cap its length first; those differ per field.
"""

from __future__ import annotations

import unicodedata

# Joiners inside emoji (a family) and in Persian and Indic words; every other format character is refused.
_JOINERS = "\u200c\u200d"
# Letters and symbols by category, but drawn as nothing: Hangul fillers and the blank braille cell.
_BLANKS = "\u115f\u1160\u3164\uffa0\u2800"


def visible_name(value: str) -> str:
    """The value itself; a ValueError (so a 422 from a pydantic validator) if it isn't fit to show."""
    categories = [(ch, unicodedata.category(ch)) for ch in value]
    # Cc control, Cf format (bidi overrides, zero-width space), Cs lone surrogates,
    # Cn unassigned and noncharacters, Zl/Zp line breaks.
    if any(cat in ("Cc", "Cf", "Cs", "Cn", "Zl", "Zp") and ch not in _JOINERS for ch, cat in categories):
        raise ValueError("can't contain control, format or unassigned characters")
    if not any(cat[0] in "LNPS" and ch not in _BLANKS for ch, cat in categories):
        raise ValueError("needs at least one visible character")
    return value


def is_visible_name(value: str | None) -> bool:
    """Whether a stored name, maybe older than the rule, is fit to show."""
    try:
        return value is not None and bool(visible_name(value))
    except ValueError:
        return False
