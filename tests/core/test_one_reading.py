"""One reading, one text: the instruments, the QML `Format` singleton and the plots all write a value the same way.

Ties round away from zero on the decimal as written (the shortest text that reads back to the float), so
9.995 A is "10.0 A" and 0.0625 V is "0.063 V" on the instruments, in a plot's tooltip and on an axis.
"""

import math

import pytest

from nanoapp_core import numbers
from nanoapp.formatqml import Format
from nanoapp_core.plotmodel import tick_text

VALUES = [
    *(
        0.0,
        -0.0,
        1.2345,
        -1.2345,
        0.0005,
        -0.0005,
        0.0625,
        -0.0625,
        999.95,
        9.995,
        1.005,
    ),
    *(2.675, 0.0001235, 12.35, 999.5e-9, 999.4e-9, 1e-18, 1e12, 48.3e-9),
    *(float("nan"), float("inf"), float("-inf"), None),
]
UNITS = ["V", "A", "m", "Ohm", "mV", "nA", "kOhm", "Hz", "s", ""]


@pytest.mark.parametrize("unit", UNITS)
@pytest.mark.parametrize("value", VALUES)
def test_every_path_writes_a_reading_the_same(value: float | None, unit: str) -> None:
    number, shown = numbers.reading_parts(value, unit)
    text = numbers.reading(value, unit)
    assert text.split(" ")[0] == number
    # a missing or not finite value is a lone dash, like `amount`
    assert text == numbers.DASH if number == numbers.DASH else text.endswith(shown)
    assert Format().reading(value, unit) == text


@pytest.mark.parametrize("unit", ["A", "Ohm", "m", "s"])
@pytest.mark.parametrize("value", VALUES)
def test_a_plot_scales_the_way_the_instruments_do(
    value: float | None, unit: str
) -> None:
    """The unscaled-volts variant (a lock-in's 3 µV on a map) is the same function with a flag."""
    assert numbers.reading_parts(value, unit, fixed_volts=False) == (
        numbers.reading_parts(value, unit)
    )


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (1.2345, "1.235"),  # as written it is a tie, though the float is a hair below
        (0.0005, "0.001"),
        (0.0625, "0.063"),
        (-0.0625, "-0.063"),
        (999.95, "999.950"),
        (0.0, "0.000"),
        (-0.0001, "0.000"),
    ],
)
def test_volts_are_three_decimals_with_ties_away_from_zero(
    value: float, text: str
) -> None:
    assert numbers.reading_parts(value, "V") == (text, "V")
    assert numbers.fixed(value, 3) == text


@pytest.mark.parametrize(
    ("value", "unit", "parts"),
    [
        (9.995, "A", ("10.0", "A")),
        (1.005, "A", ("1.01", "A")),
        (0.0001235, "A", ("124", "µA")),
        (12.35, "mV", ("12.4", "mV")),
        (999.95, "m", ("1.00", "km")),
        (-2.675, "A", ("-2.68", "A")),
        (1.2345, "A", ("1.23", "A")),
        (1.2355, "A", ("1.24", "A")),
    ],
)
def test_three_significant_digits_with_ties_away_from_zero(
    value: float, unit: str, parts: tuple[str, str]
) -> None:
    assert numbers.reading_parts(value, unit) == parts


@pytest.mark.parametrize(
    ("value", "step"),
    [
        (0.125, 0.05),
        (0.0625, 0.01),
        (1.005, 0.01),
        (-0.125, 0.05),
        (2.5, 5.0),
        (-0.04, 0.1),
    ],
)
def test_an_axis_tick_rounds_as_a_reading_does(value: float, step: float) -> None:
    places = max(0, -math.floor(math.log10(step) + 1e-9))
    assert tick_text(value, step) == numbers.fixed(value, places)
    assert (
        not tick_text(value, step).startswith("-0")
        or float(tick_text(value, step)) != 0
    )
