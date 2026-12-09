"""How values are written (`nanoapp.formatting`, `nanoapp.formatqml`): the same text the screens always showed."""

import math

import pytest

from nanoapp import formatting
from nanoapp.formatqml import Format, local_time, written


@pytest.mark.parametrize(
    ("value", "unit", "text"),
    [
        (0.5, "V", "0.500 V"),
        (-0.0001, "V", "0.000 V"),
        (-0.0, "V", "0.000 V"),
        (48.3e-9, "A", "48.3 nA"),
        (999.6e-9, "A", "1.00 µA"),
        (12345.678, "Ohm", "12.3 kOhm"),
        (2.5e-3, "mV", "0.00250 mV"),
        (0, "A", "0 A"),
        (3, "", "3.00 "),
        (None, "V", "– V"),
        ("0.5", "A", "– A"),
        (math.nan, "", "–"),
        (math.inf, "A", "– A"),
        (True, "A", "– A"),
    ],
)
def test_a_reading_is_written_as_the_bench_writes_it(
    value: object, unit: str, text: str
) -> None:
    assert formatting.reading(value, unit) == text


def test_a_tie_rounds_away_from_zero_as_a_script_does() -> None:
    assert formatting.fixed(1.25, 1) == "1.3"
    assert formatting.fixed(-1.25, 1) == "-1.3"
    assert formatting.fixed(2.0, 0) == "2"
    assert formatting.fixed(0.0005, 3) == "0.001"


@pytest.mark.parametrize(
    ("seconds", "short", "long"),
    [
        (0, "0:00", "00:00"),
        (38.7, "0:38", "00:38"),
        (65, "1:05", "01:05"),
        (3599, "59:59", "59:59"),
        (3900.5, "65:00", "1:05:00"),
        (-4, "0:00", "00:00"),
        (math.nan, "0:00", "00:00"),
    ],
)
def test_a_duration_is_minutes_and_seconds_then_hours(
    seconds: float, short: str, long: str
) -> None:
    assert formatting.elapsed(seconds) == short
    assert formatting.duration(seconds) == long


def test_amount_text_and_minus_and_file_name() -> None:
    assert formatting.amount(5.0, "V") == "5 V"
    assert formatting.amount("0.001", "") == "0.001"
    assert formatting.amount(0.25, "A") == "0.25 A"
    assert formatting.minus("-20") == "−20"
    assert formatting.minus("20") == "20"
    assert formatting.file_name("C:\\data\\run 1.csv") == "run 1.csv"
    assert formatting.file_name("/a/b/c.png") == "c.png"


def test_a_stamp_is_written_in_the_language_of_the_app() -> None:
    stamp = "2026-05-21T14:03:17+00:00"
    local = local_time(stamp)
    assert local is not None
    assert written(stamp, "yyyy-MM-dd HH:mm", "en") == local.strftime("%Y-%m-%d %H:%M")
    assert written(stamp, "HH:mm:ss", "en") == local.strftime("%H:%M:%S")
    assert written(stamp, "d MMM", "en").endswith(local.strftime("May"))
    assert written(stamp, "d MMM", "it").endswith("mag")
    assert written("not a stamp", "d MMM", "en") == ""


def test_the_slots_are_the_functions() -> None:
    api = Format()
    assert api.reading(0.5, "V") == "0.500 V"
    assert api.duration(65) == "01:05"
    assert api.elapsed(65) == "1:05"
    assert api.fixed(1.25, 1) == "1.3"
    assert api.when("2026-05-21T14:03:17+00:00", "en") != ""
    assert api.day("junk", True, "en") == ""
