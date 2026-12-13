"""The QML `Format` singleton (`nanoapp.formatqml`): dates in the app's language, the slots as the functions."""

from nanoapp_core import numbers

from nanoapp.formatqml import Format, local_time, written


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


def test_a_map_and_a_reading_round_one_number_the_same_way() -> None:
    from nanoapp import mapitem

    assert numbers.reading(9.995, "A").startswith("10.0")
    assert mapitem._sig(9.995) == "10"
    assert mapitem._places(9.995) == 0
    assert mapitem._text(0.125, 2) == "0.13"


def test_a_stamp_out_of_the_calendar_stays_as_written() -> None:
    stamp = "9999-12-31T23:59:59-05:00"
    assert numbers.clock(stamp) == stamp
    assert Format().clock(stamp, "en") == stamp
    assert Format().when(stamp, "en") == ""


def test_the_slot_and_the_function_write_the_same_clock() -> None:
    stamp = "2026-12-09T19:36:41.825+00:00"
    assert Format().clock(stamp, "it") == numbers.clock(stamp)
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


def test_a_stamp_out_of_the_calendar_is_no_date() -> None:
    stamp = "9999-12-31T23:59:59-05:00"
    assert Format().clock(stamp, "en") == stamp
    assert Format().when(stamp, "en") == ""


def test_the_file_name_is_the_last_part_whichever_slash() -> None:
    assert Format().fileName("C:\\data\\run 1.csv") == "run 1.csv"
    assert Format().fileName("/a/b/c.png") == "c.png"
