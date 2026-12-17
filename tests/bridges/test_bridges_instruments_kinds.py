"""The instruments bridge for M6.4: kinds from declarations, channels with their kinds, list roles,
kept channels and the Zero a kept channel still allows."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from nanoapp_core.live.views import (
    KeptChannel,
    NotSafe,
    SearchView,
    SettingView,
    ZeroView,
)

from tools.fakes import instruments as fake
from nanoapp.bridges.instruments.convert import convert
from nanoapp_core.numbers import DASH
from tests.bridges.test_bridges_instruments_actions import seen
from tests.bridges_support import FakeFactory, Set, enter_project, until
from tools.fakes.instruments import FakeLive, blank_view
from tests.bridges.test_bridges_instruments_view import instrument, role
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support",)

DC = {"en": "DC source", "it": "Sorgente DC"}


def live_with(
    instruments_set: Set, fake_live: FakeFactory, view: Any = None
) -> FakeLive:
    fake_live.setup = lambda live: setattr(live, "current", view or fake.lists_view())
    enter_project(instruments_set)
    until(lambda: instruments_set.instruments.instruments, what="the view")
    return fake_live.live


# the role dict


def test_what_could_not_be_made_safe_is_shown_in_the_unit_core_names() -> None:
    hertz = role(setting=SettingView("frequency", "Hz"))
    view = blank_view(
        roles=(hertz,),
        zero=ZeroView(
            "failed", (NotSafe("gate", "smu1:a", Problem("lost"), 1500.0, "Hz"),)
        ),
    )
    (entry,) = convert(view, {})["notSafe"]
    assert (entry["value"], entry["unit"]) == ("1.50", "kHz")
    gone = NotSafe(
        "gone", "x:a", Problem("lost"), 0.5, "V"
    )  # a role the view no longer has
    view = blank_view(zero=ZeroView("failed", (gone,)))
    (entry,) = convert(view, {})["notSafe"]
    assert (entry["value"], entry["unit"]) == ("0.500", "V")
    bare = blank_view(
        roles=(role(setting=None),),
        zero=ZeroView("failed", (NotSafe("gate", "smu1:a", Problem("lost"), 2.0),)),
    )
    (entry,) = convert(bare, {})["notSafe"]
    assert entry["unit"] == ""  # a kind that declares no unit: none


# list roles and instruments


def test_an_instrument_lists_its_channels_with_their_kinds() -> None:
    (shown,) = convert(fake.lists_view(), {}, "it")["instruments"]
    assert shown["channels"][0] == "ref"  # the names stay as they were
    kinds = {c["name"]: c["kinds"] for c in shown["channelKinds"]}
    assert [c["name"] for c in shown["channelKinds"]] == shown["channels"]
    assert kinds["ref"] == [
        {"name": "LockIn", "label": "Lock-in"},
        {"name": "FrequencySource", "label": "Sorgente di frequenza"},
    ]
    assert kinds["aux2"] == [{"name": "DCSource", "label": "Sorgente DC"}]
    assert kinds["in4"] == [{"name": "Voltmeter", "label": "Voltmetro"}]
    plain = instrument(channels=("a",), channel_kinds=(("a", ("SourceMeter",)),))
    (shown,) = convert(blank_view(instruments=(plain,)), {})["instruments"]
    assert shown["channelKinds"] == [  # no label given: the kind's name
        {
            "name": "a",
            "kinds": [{"name": "SourceMeter", "label": "SourceMeter"}],
            "wiredTo": "",
            "limits": [],
            "switches": [],
            "settable": False,
            "setUnit": "",
            "setText": "",
            "setError": {},
            "cannotSet": {},
        }
    ]
    (none,) = convert(blank_view(instruments=(instrument(channels=("a",)),)), {})[
        "instruments"
    ]
    assert none["channelKinds"] == []


# slots


# kept channels and leaving


def kept(**changes: Any) -> KeptChannel:
    base = KeptChannel("lockin1", "aux1", 0.5, "V", "r1", "sources[0]")
    return replace(base, **changes)


def test_the_kept_channels_are_a_property_read_from_the_core(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    live = live_with(instruments_set, fake_live)
    instruments = instruments_set.instruments
    assert instruments.kept == []
    changes = seen(instruments.keptChanged)
    live.kept_channels = [
        kept(),
        kept(channel=None, value=None, unit="Hz", run="r2", role="x"),
    ]
    live.fire("roles")
    until(lambda: instruments.kept, what="the kept list")
    assert [
        (k["channel"], k["role"], k["value"], k["unit"], k["run"])
        for k in instruments.kept
    ] == [
        ("aux1", "sources[0]", "0.500", "V", "r1"),
        ("", "x", DASH, "Hz", "r2"),
    ]
    assert changes
    live.kept_channels = []  # taken back (a Zero, or a hand set)
    live.fire("roles")
    until(lambda: instruments.kept == [], what="the list to empty")


# review fixes (step 6, batch B)


def test_the_found_instruments_and_the_searches_are_sorted_for_the_sheet() -> None:
    from nanoapp_core.search import Found, Searched

    view = blank_view(
        search=SearchView(
            True,
            (
                Found("b", "b", "beta", "ADDR::2", None, False),
                Found("a", "a", "Alpha", "ADDR::9", None, False),
                Found("a", "a", "Alpha", "ADDR::1", None, False),
            ),
            (
                Searched("b", "beta", "found", None),
                Searched("a", "Alpha", "found", None),
            ),
        )
    )
    data = convert(view, {})
    assert [(f["driverName"], f["address"]) for f in data["found"]] == [
        ("Alpha", "ADDR::1"),
        ("Alpha", "ADDR::9"),
        ("beta", "ADDR::2"),
    ]
    assert [s["driverName"] for s in data["searched"]] == ["Alpha", "beta"]


# the SINE OUT's floor
def test_a_channel_whose_kind_has_a_floor_says_it_for_the_zero() -> None:
    """The SINE OUT cannot be 0: its kind's zero is 4 mV, and the entry names it where
    "All outputs to 0 V" goes (in the unit that reads it); every other channel says nothing."""
    held = {e["channel"]: e for e in convert(fake.lockin_view(), {})["held"]}
    assert held["lockin1:sine"]["zeroFloor"] == {"value": "4", "unit": "mV"}
    assert held["lockin1:aux1"]["zeroFloor"] == {}
    assert held["lockin1:ref"]["zeroFloor"] == {}
