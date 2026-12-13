"""How values are read and written (`nanoapp_core.numbers`): the same text the screens always showed."""

import math

import pytest
from nanoapp_core import numbers
from nanoapp_core.numbers import axis_prefix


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
        (None, "V", "–"),
        ("0.5", "A", "–"),
        (math.nan, "", "–"),
        (math.inf, "A", "–"),
        (True, "A", "–"),
    ],
)
def test_a_reading_is_written_as_the_bench_writes_it(
    value: object, unit: str, text: str
) -> None:
    assert numbers.reading(value, unit) == text


def test_a_tie_rounds_away_from_zero_as_a_script_does() -> None:
    assert numbers.fixed(1.25, 1) == "1.3"
    assert numbers.fixed(-1.25, 1) == "-1.3"
    assert numbers.fixed(2.0, 0) == "2"
    assert numbers.fixed(0.0005, 3) == "0.001"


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
    assert numbers.elapsed(seconds) == short
    assert numbers.duration(seconds) == long


def test_amount_text_and_minus() -> None:
    assert numbers.amount(5.0, "V") == "5 V"
    assert numbers.amount("0.001", "") == "0.001"
    assert numbers.amount(0.25, "A") == "0.25 A"
    assert numbers.minus("-20") == "−20"
    assert numbers.minus("20") == "20"


def test_an_amount_without_a_value_is_a_dash_alone_not_a_dash_and_a_unit() -> None:
    assert numbers.amount("–", "A") == "–"
    assert numbers.amount(None, "A") == "–"
    assert numbers.amount("", "V") == "–"
    assert numbers.amount(0, "A") == "0 A"


@pytest.mark.parametrize(
    ("value", "unit", "text"),
    [
        (1e9, "Hz", "1 GHz"),
        ("1000000000", "Hz", "1 GHz"),
        (102000, "Hz", "102 kHz"),
        (0.001, "V", "0.001 V"),
        (1.0, "V", "1 V"),
        (0.0, "s", "0 s"),
        (3, "", "3"),
        (2.5e-3, "mV", "0.0025 mV"),
        ("abc", "V", "abc V"),
        (0.0002, "V", "0.0002 V"),
        (0.0004, "V", "0.0004 V"),
        (1e-6, "V", "0.000001 V"),
        (1500, "V", "1500 V"),
        (1000.5, "Hz", "1.0005 kHz"),
        (1000, "Hz", "1 kHz"),
        (0.12345, "A", "123.45 mA"),
        (0, "V", "0 V"),
        (-0.0, "V", "0 V"),
        (-0.0002, "V", "-0.0002 V"),
        (math.nan, "V", "–"),
        (math.inf, "Hz", "–"),
        (-math.inf, "", "–"),
        ("nan", "V", "–"),
    ],
)
def test_a_limit_is_written_with_the_si_prefix_readings_use(
    value: object, unit: str, text: str
) -> None:
    assert numbers.quantity(value, unit) == text


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (9.995, "10"),
        (-9.995, "-10"),
        (6.605, "6.61"),
        (0.4, "0.4"),
        (0.0, "0"),
        (-0.0, "0"),
        (1234.5, "1230"),
        (999.5, "1000"),
        (-1e-12, "-1e-12"),
        (2.5e-7, "2.5e-7"),
        (0.00001, "0.00001"),
    ],
)
def test_three_significant_digits_round_half_up_like_a_reading(
    value: float, text: str
) -> None:
    assert numbers.significant(value) == text


def test_a_log_stamp_shows_as_local_clock_time() -> None:
    from datetime import datetime

    stamp = "2026-12-09T19:36:41.825+00:00"
    local = datetime.fromisoformat(stamp).astimezone().strftime("%H:%M:%S")
    assert numbers.clock(stamp) == local
    assert numbers.clock("14:02:13") == "14:02:13"  # already a clock time
    assert numbers.clock("") == ""
    assert numbers.clock("garbage") == "garbage"


def test_two_distinct_typed_values_never_read_the_same() -> None:
    values = [
        0.0002,
        0.0004,
        0.001,
        0.0012,
        1000,
        1000.5,
        1000.25,
        0.12345,
        0.1234,
        102000,
        102001,
        1e9,
        1e9 + 1,
    ]
    for unit in ("V", "A", "Hz", "mV", ""):
        texts = [numbers.quantity(v, unit) for v in values]
        assert len(set(texts)) == len(values), (unit, texts)


@pytest.mark.parametrize(
    ("lo", "hi", "prefix", "factor"),
    [
        (0.0, 6e-6, "µ", 1e-6),
        (-2e-9, 5e-9, "n", 1e-9),
        (-1.0, 1.0, "", 1.0),
        (0.0, 3e-4, "µ", 1e-6),
        (0.0, 0.0, "", 1.0),
        (0.0, 4e3, "k", 1e3),
        (1e-20, 1e-19, "f", 1e-15),
    ],
)
def test_axis_prefix_is_one_prefix_for_the_whole_axis(
    lo: float, hi: float, prefix: str, factor: float
) -> None:
    assert axis_prefix(lo, hi) == (prefix, factor)


@pytest.mark.parametrize(
    "seconds, words",
    [
        (7.2, "7 s"),
        (59.0, "59 s"),
        (60.0, "1 min"),
        (720.0, "12 min"),
        (3600.0, "1 h"),
        (3600.0 + 25 * 60, "1 h 25 min"),
        (2 * 3600.0, "2 h"),
    ],
)
def test_a_span_is_told_in_words(seconds, words):
    assert numbers.span_words(seconds) == words
