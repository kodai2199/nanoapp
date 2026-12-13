"""Numbers and texts the bench screen shows: the shortest number, refusal details, what a plugin needs."""

from __future__ import annotations

import math
import re
from decimal import Decimal
from typing import Any

from nanoapp_core.numbers import finite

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


def _detail(detail: object) -> str:
    if detail is None:
        return ""
    if isinstance(detail, float):
        return short_number(detail) or str(detail)
    if isinstance(detail, (tuple, list)):
        return " ".join(_detail(part) for part in detail)
    return str(detail)


def _kept_parts(detail: object) -> list[Any]:
    """The detail of the refusal `kept` as `[role, channel, value, unit]`: the screen words it."""
    role, channel, value, unit = (list(detail) + [None] * 4)[:4]  # type: ignore[call-overload]
    number = float(value) if finite(value) else None
    return [str(role or ""), str(channel or ""), number, str(unit or "")]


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
