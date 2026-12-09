"""How numbers, units and durations are written: pure Python, no Qt.

The QML never formats a number itself: the `Format` singleton (`formatqml.py`) calls these. A text
the screens show through here reads the same in every language, so none of it is translated.
"""

from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal

from nanoapp.plotmath import PREFIXES

DASH = "–"
_BASE_UNITS = {"V", "A", "Ohm", "Ω", "W", "S", "Hz", "s", "F", "H", "C", "J"}


def _finite(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def fixed(value: float, places: int) -> str:
    """`value` with exactly `places` decimals, a tie going away from zero: ``fixed(1.25, 1)`` is "1.3"."""
    exact = Decimal(value) if value != 0 else Decimal(0)  # no "-0"
    return format(
        exact.quantize(Decimal(1).scaleb(-max(0, places)), rounding=ROUND_HALF_UP), "f"
    )


def text_of(value: object) -> str:
    """A value the way a script writes it: 5.0 is "5", a string stays itself."""
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e21:
        return str(int(value))
    return "" if value is None else str(value)


def amount(value: object, unit: str) -> str:
    """A number and its unit: "0.001 V" (no unit: the number alone)."""
    return f"{text_of(value)} {unit}" if unit != "" else text_of(value)


def minus(text: str) -> str:
    """A number as it reads: with the true minus sign."""
    return "−" + text[1:] if text.startswith("-") else text


def file_name(path: str) -> str:
    """The last part of a path, whichever slash it uses."""
    return path.split("/")[-1].split("\\")[-1]


def _whole(seconds: float) -> int:
    return max(0, math.floor(seconds)) if math.isfinite(seconds) else 0


def elapsed(seconds: float) -> str:
    """Whole seconds as minutes and seconds: "0:42"."""
    whole = _whole(seconds)
    return f"{whole // 60}:{whole % 60:02d}"


def duration(seconds: float) -> str:
    """Seconds as "00:38" (minutes and seconds), or "1:05:00" from the hour on."""
    whole = _whole(seconds)
    if whole >= 3600:
        return f"{whole // 3600}:{whole // 60 % 60:02d}:{whole % 60:02d}"
    return f"{whole // 60:02d}:{whole % 60:02d}"


def reading(value: object, unit: str) -> str:
    """A reading as the bench writes it: "0.500 V", "48.3 nA", "–" without a number.

    Volts are fixed, three decimals; anything else three significant digits with the SI prefix
    that fits (a unit already carrying one is not scaled again). Only a real number counts.
    """
    end = f" {unit}" if unit != "" else ""
    if not _finite(value):
        return DASH + end
    assert isinstance(value, (int, float))
    if unit == "V":
        text = fixed(value, 3)
        return ("0.000" if float(text) == 0 else text) + end
    if value == 0:
        return "0" + end
    exact = Decimal(value)
    rounded = float(
        exact.quantize(Decimal(1).scaleb(exact.adjusted() - 2), rounding=ROUND_HALF_UP)
    )
    exponent = math.floor(math.log10(abs(rounded)))
    prefixed = len(unit) > 1 and unit[0] in "fpnµumkMG" and unit[1:] in _BASE_UNITS
    step = (
        0 if prefixed or unit == "" else max(-15, min(9, math.floor(exponent / 3) * 3))
    )
    text = fixed(rounded / 10.0**step, 2 - (exponent - step))
    return f"{text} {PREFIXES[step]}{unit}"
