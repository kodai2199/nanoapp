"""The instruments bridge, limits with SI prefixes: "1" beside "µA", never "0.000001" beside "A"; what is typed
in the field is read in the unit the field shows, and saved in amps."""

from typing import Any

import pytest
from nanoapp_core.live import limits
from nanoapp_core.live.views import LimitView, ReadingView

from nanoapp.bridges.instruments.convert import convert
from nanoapp.bridges.instruments.words import in_shown_unit, si_step
from tests.bridges.test_bridges_instruments_view import instrument, role
from tests.bridges_support import FakeFactory, Set, enter_project, until
from tools.fakes.instruments import blank_view

pytest_plugins = ("tests.bridges_support",)

# (limit, value, default) and the field's number and unit
SHOWN = [
    (("current_limit", "A", 1e-6, None), ("1", "µA")),
    (("current_limit", "A", 1e-4, 1e-6), ("100", "µA")),
    (("current_limit", "A", 2.5e-3, None), ("2.5", "mA")),
    (("current_limit", "A", 5e-9, None), ("5", "nA")),
    (("current_limit", "A", 0.5, None), ("0.5", "A")),
    (("current_limit", "A", None, 1e-6), ("", "µA")),  # empty: the unit of its default
    (("max_voltage", "V", 25.0, 200.0), ("25", "V")),
    (("max_step", "V", 0.1, None), ("0.1", "V")),  # 0.1 stays 0.1, as in the mockup
    (("step_delay", "s", 0.3, None), ("0.3", "s")),
    (("step_delay", "s", 0.001, None), ("1", "ms")),
    (("max_rate", "V/s", 0.001, None), ("0.001", "V/s")),  # a compound unit stays plain
]


def shown_limit(name: str, unit: str, value: Any, default: Any) -> dict[str, Any]:
    one = instrument(
        channel_kinds=(("a", ("SourceMeter",)),),
        channel_limits=(("a", (LimitView(name, unit, value, None, default),)),),
    )
    (item,) = convert(blank_view(instruments=(one,)), {})["instruments"]
    (field,) = item["channelKinds"][0]["limits"]
    return field


@pytest.mark.parametrize(("limit", "shown"), SHOWN)
def test_a_limit_shows_with_an_si_prefix_when_small(limit, shown) -> None:
    field = shown_limit(*limit)
    assert (field["text"], field["unit"]) == shown
    assert field["good"] == shown[0]


def test_the_default_is_told_in_the_unit_the_field_shows() -> None:
    field = shown_limit("current_limit", "A", 5e-3, 1e-6)
    assert (field["text"], field["unit"], field["defaultText"]) == ("5", "mA", "0.001")


@pytest.mark.parametrize(
    ("typed", "step", "amps"),
    [
        ("1", -6, 1e-6),  # a plain number is in the unit the field shows
        ("100", -6, 1e-4),
        ("0,5", -3, 0.5e-3),
        ("1 µA", -6, 1e-6),
        ("1u", -6, 1e-6),
        ("1 mA", -6, 1e-3),  # what is said stays what is said
        ("1e-6", -6, 1e-6),  # an exponent says amps
        ("5", 0, 5.0),
    ],
)
def test_what_is_typed_round_trips_to_amps(typed, step, amps) -> None:
    assert limits._parse_limit("current_limit", in_shown_unit(typed, step), "A") == amps


def test_the_shown_text_typed_back_changes_nothing() -> None:
    for (name, unit, value, default), (text, _) in SHOWN:
        if text == "" or unit == "V/s":
            continue
        step = si_step(value, default, unit)
        assert limits._parse_limit(name, in_shown_unit(text, step), unit) == value


def test_the_slot_reads_a_plain_number_in_the_unit_the_field_shows(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    both = (LimitView("current_limit", "A", 1e-6), LimitView("max_voltage", "V", 25.0))
    one = instrument(
        channel_kinds=(("a", ("SourceMeter",)),), channel_limits=(("a", both),)
    )
    view = blank_view(instruments=(one,), ready=True, next="", waiting=())
    fake_live.setup = lambda live: setattr(live, "current", view)
    enter_project(instruments_set)
    until(lambda: instruments_set.instruments.instruments, what="the view")
    live = fake_live.live
    instruments_set.instruments.setChannelLimit("smu1", "a", "current_limit", "5")
    instruments_set.instruments.setChannelLimit("smu1", "a", "current_limit", "5 mA")
    instruments_set.instruments.setChannelLimit("smu1", "a", "current_limit", "1e-6")
    instruments_set.instruments.setChannelLimit("smu1", "a", "max_voltage", "5")
    assert live.called("set_channel_limit") == [
        ("smu1", "a", "current_limit", "5µ"),
        ("smu1", "a", "current_limit", "5 mA"),
        ("smu1", "a", "current_limit", "1e-6"),
        ("smu1", "a", "max_voltage", "5"),
    ]


def test_each_channels_reading_is_there_to_show() -> None:
    reading = (
        ReadingView("voltage", "V", 0.1, 1.0),
        ReadingView("current", "A", 48e-9, 1.0),
    )
    shown = convert(blank_view(roles=(role(channel="smu1:b", readings=reading),)), {})
    assert [(r["value"], r["unit"], r["set"]) for r in shown["readings"]["smu1:b"]] == [
        ("0.100", "V", True),
        ("48.0", "nA", False),
    ]
