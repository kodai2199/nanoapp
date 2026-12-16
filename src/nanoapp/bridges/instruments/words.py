"""Numbers and texts the instruments screen shows: the shortest number, refusal details, what a plugin needs."""

from __future__ import annotations

import math
import re
from decimal import Decimal
from typing import Any

from nanoapp_core.numbers import PREFIXES, finite

_URL_END = re.compile(r" \((\S+://\S+)\)$")


def short_number(value: float | None) -> str:
    """The shortest text that reads back to the same number ("25", "0.01"); "" for none.

    No exponent between 1e-9 and 1e9 ("0.00001", not "1e-05").
    """
    if not finite(value):
        return ""
    text = repr(float(value))  # type: ignore[arg-type]
    if "e" in text and 1e-9 <= abs(value) < 1e9:  # type: ignore[operator]
        text = format(Decimal(text), "f")
    return text[:-2] if text.endswith(".0") else text


_SCALED = ("A", "V", "s")


def si_step(value: float | None, default: float | None, unit: str) -> int:
    """The power of ten a limit is shown in: its own value's, else the kind's default's, when
    that is below 0.1 (1e-6 A reads "1" µA, 0.1 V stays "0.1" V); 0 for any other unit."""
    shown = value if finite(value) and value != 0 else default
    if unit not in _SCALED or not finite(shown) or shown == 0 or abs(shown) >= 0.1:  # type: ignore[arg-type]
        return 0
    return max(
        (step for step in PREFIXES if step < 0 and abs(shown) >= 10**step), default=-12
    )  # type: ignore[arg-type]


def si_number(value: float | None, step: int) -> str:
    """`value` as short text in the unit `step` names ("1" for 1e-6 at -6), exact in decimals."""
    if not finite(value):
        return ""
    return short_number(float(Decimal(repr(float(value))).scaleb(-step)))  # type: ignore[arg-type]


def in_shown_unit(text: str, step: int) -> str:
    """What a plain number typed in a limit field means: what the field shows next to it, so
    "5" beside "µA" is 5 µA. A number with an exponent ("1e-6") or letters ("1 mA") says it itself."""
    if step and re.fullmatch(
        r"\s*[+-]?[0-9]+([.,][0-9]*)?\s*|\s*[+-]?[.,][0-9]+\s*", text
    ):
        return text.strip() + PREFIXES[step]
    return text


def si_unit(unit: str, step: int) -> str:
    return PREFIXES[step] + unit if unit else unit


def _needs(texts: Any) -> list[dict[str, str]]:
    """What a plugin says must be installed, as `{name, why, url}` maps.

    The core words each item "name: why (url)"; the parts are taken apart here, so that
    QML never parses words. A url is a parenthesised address with a scheme at the very end.
    """
    found = []
    for text in texts:
        url = _URL_END.search(text)
        if url is not None:
            text = text[: url.start()]
        name, _, why = text.partition(": ")
        found.append({"name": name, "why": why, "url": url.group(1) if url else ""})
    return found


def _seconds_left(seconds: float | None) -> int:
    """Whole seconds an estimate says are left, rounded up; -1 when there is none."""
    return -1 if seconds is None else max(0, math.ceil(seconds - 1e-9))
