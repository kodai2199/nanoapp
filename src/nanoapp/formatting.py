"""How numbers, units and durations are written: pure Python, no Qt.

The QML never formats a number itself: the `Format` singleton (`formatqml.py`) calls these. A text
the screens show through here reads the same in every language, so none of it is translated.
"""

from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal

DASH = "–"
PREFIXES = {
    -15: "f",
    -12: "p",
    -9: "n",
    -6: "µ",
    -3: "m",
    0: "",
    3: "k",
    6: "M",
    9: "G",
}
_BASE_UNITS = {"V", "A", "Ohm", "Ω", "W", "S", "Hz", "s", "F", "H", "C", "J"}


def finite(value: object) -> bool:
    """A real number that is not NaN or infinite (a bool is no number here)."""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def prefixed(unit: str) -> bool:
    """The unit carries an SI prefix already ("mV", "nA"): it is not scaled again."""
    return len(unit) > 1 and unit[0] in "fpnµumkMG" and unit[1:] in _BASE_UNITS


def _decimal(value: float) -> Decimal:
    """The number as written: the shortest text that reads back to the float (1.005, not 1.00499...)."""
    return Decimal(repr(float(value)))


def fixed(value: float, places: int) -> str:
    """`value` with exactly `places` decimals, ties away from zero: ``fixed(1.25, 1)`` is "1.3".

    The one rounding of the app: readings, tooltips and axis ticks all come through here. Never "-0".
    """
    places = max(0, places)
    text = format(
        _decimal(value).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP),
        "f",
    )
    return text[1:] if text.startswith("-") and not text.strip("-0.") else text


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


def reading_parts(
    value: object, unit: str, fixed_volts: bool = True
) -> tuple[str, str]:
    """``(number, unit)`` of a reading as the bench writes it; the decimal mark is always a point.

    Volts are fixed, three decimals ("0.100"), unless `fixed_volts` is off (then they scale like
    anything else: "1.20 mV"); anything else gets three significant digits and an SI prefix from f to G
    on the unit ("48.3", "nA"); an exact zero is "0". A missing or not finite value is a dash and the
    plain unit. A unit that carries a prefix already ("mV") keeps it and the number is not scaled.
    """
    if not finite(value):
        return DASH, unit
    assert isinstance(value, (int, float))
    if unit == "V" and fixed_volts:
        text = fixed(value, 3)
        return ("0.000" if float(text) == 0 else text), unit
    if value == 0:
        return "0", unit
    # round to three significant digits first, so 999.5e-9 becomes 1.00e-6, not "1000" n
    number = _decimal(value)
    rounded = number.quantize(
        Decimal(1).scaleb(number.adjusted() - 2), rounding=ROUND_HALF_UP
    )
    if prefixed(unit):
        return format(rounded, "f"), unit
    step = max(-15, min(9, rounded.adjusted() // 3 * 3)) if unit else 0
    scaled = rounded.scaleb(-step)
    text = format(scaled.quantize(Decimal(1).scaleb(scaled.adjusted() - 2)), "f")
    return text, PREFIXES[step] + unit


def reading(value: object, unit: str) -> str:
    """A measured value as the screens show it: "0.500 V", "48.3 nA", "–" without a number."""
    number, shown = reading_parts(value, unit)
    if number == DASH:
        return DASH + (f" {shown}" if shown else "")
    return f"{number} {shown}"
