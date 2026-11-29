"""Numbers as a person types them, one rule for the whole core. Standard library only.

The rule is `live._parse_number`'s, kept in step by `tests/test_numtext.py` until `live`
adopts this one: optional sign, digits with at most one decimal separator ("." or ","),
optional exponent, surrounding spaces allowed; nothing else ("1_0", "1 000", "1,0,0",
"inf", "nan" and anything that does not fit in a float are refused).
"""

from __future__ import annotations

import math
import re

__all__ = ["parse_number"]

_NUMBER = re.compile(r"[+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][+-]?\d+)?")


def parse_number(text: str) -> float | None:
    """The finite number `text` holds, or None when it is not one (or not text)."""
    if not isinstance(text, str):
        return None
    cleaned = text.strip()
    if not _NUMBER.fullmatch(cleaned):
        return None
    try:
        value = float(cleaned.replace(",", "."))
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    return value + 0.0  # -0 becomes 0
