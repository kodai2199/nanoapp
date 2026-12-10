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
    assert api.quantity(1e9, "Hz") == "1 GHz"
    assert api.when("2026-05-21T14:03:17+00:00", "en") != ""
    assert api.day("junk", True, "en") == ""


def test_an_amount_without_a_value_is_a_dash_alone_not_a_dash_and_a_unit() -> None:
    assert formatting.amount("–", "A") == "–"
    assert formatting.amount(None, "A") == "–"
    assert formatting.amount("", "V") == "–"
    assert formatting.amount(0, "A") == "0 A"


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
    assert formatting.quantity(value, unit) == text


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
    assert formatting.significant(value) == text


def test_a_map_and_a_reading_round_one_number_the_same_way() -> None:
    from nanoapp import mapitem

    assert formatting.reading(9.995, "A").startswith("10.0")
    assert mapitem._sig(9.995) == "10"
    assert mapitem._places(9.995) == 0
    assert mapitem._text(0.125, 2) == "0.13"


def test_a_log_stamp_shows_as_local_clock_time() -> None:
    from datetime import datetime

    stamp = "2026-12-09T19:36:41.825+00:00"
    local = datetime.fromisoformat(stamp).astimezone().strftime("%H:%M:%S")
    assert formatting.clock(stamp) == local
    assert formatting.clock("14:02:13") == "14:02:13"  # already a clock time
    assert formatting.clock("") == ""
    assert formatting.clock("garbage") == "garbage"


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
        texts = [formatting.quantity(v, unit) for v in values]
        assert len(set(texts)) == len(values), (unit, texts)


def test_a_stamp_out_of_the_calendar_stays_as_written() -> None:
    stamp = "9999-12-31T23:59:59-05:00"
    assert formatting.clock(stamp) == stamp
    assert Format().clock(stamp, "en") == stamp
    assert Format().when(stamp, "en") == ""


def test_the_slot_and_the_function_write_the_same_clock() -> None:
    stamp = "2026-12-09T19:36:41.825+00:00"
    assert Format().clock(stamp, "it") == formatting.clock(stamp)
    assert Format().clock("garbage", "en") == "garbage"


def test_the_short_date_has_a_year_only_when_it_is_not_this_year() -> None:
    from datetime import datetime

    this_year = datetime.now().astimezone().year
    now = f"{this_year}-05-17T12:05:00+00:00"
    old = "2019-05-07T12:05:00+00:00"
    assert " mag " in Format().shortWhen(now, "it")
    assert str(this_year) not in Format().shortWhen(now, "it")
    assert Format().shortWhen(old, "en") == Format().longWhen(old, "en")
    assert Format().shortWhen("garbage", "en") == ""
