"""The instruments bridge, view: every field of the core's view as plain data, only what changed."""

import math
import threading
from dataclasses import replace
from typing import Any

import pytest
from nanoapp_core.live.views import (
    Choice,
    InstrumentView,
    LimitView,
    NotSafe,
    ReadingView,
    RoleView,
    SearchView,
    SettingView,
    WalkView,
    ZeroView,
)
from nanoapp_core.search import DriverInfo, Found, Searched
from nanoapp_sdk.problem import Problem

from nanoapp.bridges.instruments.convert import convert
from nanoapp.bridges.instruments.words import short_number
from nanoapp_core.numbers import DASH, reading_parts
from tests.bridges_support import FakeFactory, Set, enter_project, until
from tools.fakes.instruments import blank_view

pytest_plugins = ("tests.bridges_support",)

READINGS = [
    (0.0, "V", "0.000", "V"),
    (0.1, "V", "0.100", "V"),
    (-20, "V", "-20.000", "V"),
    (1.23456, "V", "1.235", "V"),
    (-0.0004, "V", "0.000", "V"),
    (2.0005, "V", "2.001", "V"),
    (1.24e-12, "A", "1.24", "pA"),
    (48.3e-9, "A", "48.3", "nA"),
    (0.0, "A", "0", "A"),
    (1e-3, "A", "1.00", "mA"),
    (1.0, "A", "1.00", "A"),
    (12.0, "A", "12.0", "A"),
    (100.0, "A", "100", "A"),
    (9.995, "A", "10.0", "A"),
    (999.5e-9, "A", "1.00", "µA"),
    (999.4e-9, "A", "999", "nA"),
    (999.5e-12, "A", "1.00", "nA"),
    (-2.5e-6, "A", "-2.50", "µA"),
    (1e-15, "A", "1.00", "fA"),
    (1e-18, "A", "0.00100", "fA"),
    (1e12, "A", "1000", "GA"),
    (123456.0, "Ohm", "123", "kOhm"),
    (5, "", "5.00", ""),
    (float("nan"), "A", DASH, "A"),
    (float("inf"), "A", DASH, "A"),
    (float("-inf"), "V", DASH, "V"),
    (None, "A", DASH, "A"),
    (None, "V", DASH, "V"),
    # a unit that carries its prefix already is not scaled again
    (12.3456, "mV", "12.3", "mV"),
    (1.5, "nA", "1.50", "nA"),
    (123456.0, "kOhm", "123000", "kOhm"),
    (0.0, "mV", "0", "mV"),
    (None, "mA", DASH, "mA"),
    (2.5, "Hz", "2.50", "Hz"),  # not a prefix: H is no prefix
    (2.5e-3, "s", "2.50", "ms"),
]


@pytest.mark.parametrize(("value", "unit", "text", "shown"), READINGS)
def test_the_number_formatter(value: Any, unit: str, text: str, shown: str) -> None:
    assert reading_parts(value, unit) == (text, shown)


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (25.0, "25"),
        (0.01, "0.01"),
        (-5.0, "-5"),
        (1e22, "1e+22"),
        (1e-05, "0.00001"),
        (1.5e-07, "0.00000015"),
        (1e-10, "1e-10"),
        (0.1 + 0.2, "0.30000000000000004"),
        (None, ""),
        (math.nan, ""),
        (math.inf, ""),
    ],
)
def test_the_shortest_text_of_a_limit(value: Any, text: str) -> None:
    assert short_number(value) == text
    if text and math.isfinite(value):
        assert float(text) == value


def instrument(**changes: Any) -> InstrumentView:
    base = InstrumentView(
        name="smu1",
        driver="sim-source-meter",
        driver_name="Simulated source meter",
        address="SIM::1",
        simulated=True,
        state="connected",
        reason=None,
        identity="Sim 1",
        channels=("smu1:a", "smu1:b"),
        in_use=True,
        problem=None,
    )
    return replace(base, **changes)


def role(**changes: Any) -> RoleView:
    base = RoleView(
        name="gate",
        kind="SourceMeter",
        needed_by=("fet-sweeps",),
        channel="smu1:a",
        choices=(
            Choice("smu1:a", "smu1", "a", "gate"),
            Choice("smu1:b", "smu1", "b", None),
        ),
        missing=None,
        limits=(LimitView("max_voltage", "V", 25.0), LimitView("max_step", "V", None)),
        limits_state="incomplete",
        accepted=False,
        warning_remaining=None,
        readings=(
            ReadingView("voltage", "V", 0.1, 1_700_000_000.0),
            ReadingView("current", "A", 48.3e-9, 1_700_000_001.0),
        ),
        setting=SettingView("voltage", "V"),
        can_set=True,
        cannot_set_why=None,
        walk=WalkView(2.0, "walking"),
        output=1.5,
    )
    return replace(base, **changes)


def test_the_instruments_and_the_status_items() -> None:
    states = [
        ("not connected", "idle"),
        ("preparing", "busy"),
        ("connecting", "busy"),
        ("connected", "ok"),
        ("not reachable", "bad"),
        ("not responding", "bad"),
    ]
    items = tuple(
        instrument(name=f"i{n}", state=state, in_use=n % 2 == 0)
        for n, (state, _) in enumerate(states)
    )
    shown = convert(blank_view(instruments=items), {})
    assert [(i["state"], i["status"]) for i in shown["instruments"]] == states
    assert shown["instruments"][3]["identity"] == "Sim 1"
    assert shown["instruments"][3]["channels"] == ["smu1:a", "smu1:b"]
    assert shown["instruments"][3]["inUse"] is False
    assert [s["name"] for s in shown["statusItems"]] == ["i0", "i2", "i4"]
    assert shown["statusItems"][1] == {
        "name": "i2",
        "status": "busy",
        "state": "connecting",
        "simulated": True,
    }
    sick = instrument(
        state="not reachable",
        reason=Problem("connect-timeout", {"seconds": 3.0}),
        problem=Problem(
            "wrong-system", {"plugin": "ghost", "system": "linux", "systems": []}
        ),
    )
    (one,) = convert(blank_view(instruments=(sick,)), {})["instruments"]
    assert (one["reason"]["code"], one["reason"]["facts"]) == (
        "connect-timeout",
        {"seconds": 3.0},
    )
    assert one["problem"]["code"] == "wrong-system"
    assert one["problem"]["facts"] == {
        "plugin": "ghost",
        "system": "linux",
        "systems": [],
    }


def test_an_instrument_carries_its_channels_labels_limits_and_the_suggestions() -> None:
    wired = instrument(
        wired_to=(("a", "gate"), ("", "meter")),
        limits=(
            ("", (("step_delay", 0.01),)),
            ("a", (("max_voltage", 10.0), ("max_step", 0.5))),
        ),
    )
    shown = convert(blank_view(instruments=(wired,), suggestions=("gate", "drain")), {})
    (one,) = shown["instruments"]
    assert one["wiredTo"] == {"a": "gate", "": "meter"}
    assert one["limits"] == {
        "": {"step_delay": 0.01},
        "a": {"max_voltage": 10.0, "max_step": 0.5},
    }
    assert shown["suggestions"] == ["gate", "drain"]
    (bare,) = convert(blank_view(instruments=(instrument(),)), {})["instruments"]
    assert bare["wiredTo"] == {} and bare["limits"] == {}


def test_waiting_problems_zero_and_the_rest() -> None:
    view = blank_view(
        ready=True,
        next="connect",
        waiting=(
            Problem("no-instrument"),
            Problem("no-channel"),
            Problem("not-connected", {"instrument": "smu1"}),
            Problem("connecting", {"instrument": "smu2"}),
            Problem("no-limits", {"role": "gate"}),
            Problem("limits-incomplete", {"role": "drain"}),
            Problem("zeroing"),
            Problem("paused"),
            Problem("missing", {"role": "gate", "instrument": "smu9"}),
            Problem("not-safe", {"role": "drain"}),
        ),
        roles=(role(missing=("not-on-this-pc", "smu9")),),
        instruments=(instrument(),),
        problems=(
            Problem("damaged-instruments", {"moved": "/x/instruments.toml.damaged"}),
            Problem(
                "role-kind-conflict", {"role": "gate", "kinds": ["SourceMeter", "Raw"]}
            ),
        ),
        zero=ZeroView(
            "failed",
            (
                NotSafe("gate", "smu1:a", Problem("connect-timeout", {"seconds": 3.0})),
                NotSafe("drain", "smu1:b", Problem("lost"), 2.0, "V"),
            ),
        ),
    )
    shown = convert(view, {})
    # roles belong to the experiments: the instruments wait on the instruments, a zero or a run only
    assert shown["ready"] is False and shown["todo"] == {"code": "", "name": ""}
    assert [w["code"] for w in shown["waiting"]] == [
        "no-instrument",
        "zeroing",
        "paused",
        "not-safe",
    ]
    assert [w["words"]["en"] for w in shown["waiting"]][1:] == [
        "bringing outputs to zero",
        "paused for a run",
        "drain is not at zero",
    ]
    assert [(p["code"], p["facts"]) for p in shown["problems"]] == [
        ("damaged-instruments", {"moved": "/x/instruments.toml.damaged"}),
        ("role-kind-conflict", {"role": "gate", "kinds": ["SourceMeter", "Raw"]}),
    ]
    assert shown["zeroing"] is False
    assert [
        (
            n["role"],
            n["channel"],
            n["problem"]["code"],
            n["value"],
            n["unit"],
            n["back"],
        )
        for n in shown["notSafe"]
    ] == [
        ("gate", "smu1:a", "not-brought-to-zero", "", "", True),
        ("drain", "smu1:b", "lost-at", "2.000", "V", False),
    ]
    running = convert(blank_view(zero=ZeroView("running")), {})
    assert running["zeroing"] is True and running["notSafe"] == []


def test_search_and_drivers() -> None:
    view = blank_view(
        instruments=(instrument(),),
        search=SearchView(
            True,
            found=(
                Found("p", "sim-source-meter", "Sim", "SIM::1", "one", True),
                Found(
                    "k", "keithley-2400", "Keithley", "GPIB0::25::INSTR", None, False
                ),
            ),
            searched=(Searched("sim-source-meter", "Sim", "found", None),),
        ),
        drivers=(
            DriverInfo(
                "p",
                "sim-source-meter",
                "Sim",
                ("a",),
                ("SourceMeter",),
                True,
                True,
                None,
                ("lib",),
            ),
            DriverInfo(
                "q",
                "q",
                "Q",
                (),
                (),
                False,
                False,
                Problem(
                    "wrong-system",
                    {"plugin": "q", "system": "linux", "systems": ["windows"]},
                ),
                (),
            ),
        ),
    )
    shown = convert(view, {})
    assert shown["searching"] is True
    assert [(f["address"], f["description"], f["known"]) for f in shown["found"]] == [
        ("GPIB0::25::INSTR", "", False),
        ("SIM::1", "one", True),
    ]
    assert [(x["driver"], x["outcome"], x["problem"]) for x in shown["searched"]] == [
        ("sim-source-meter", "found", {})
    ]
    assert [
        (d["driver"], d["name"], d["canSearch"], d["needs"]) for d in shown["drivers"]
    ] == [
        ("sim-source-meter", "Sim", True, [{"name": "lib", "why": "", "url": ""}]),
        ("q", "Q", False, []),
    ]
    assert shown["drivers"][0]["problem"] == {}
    assert shown["drivers"][1]["problem"]["code"] == "wrong-system"


def spy(instruments: Any) -> list[str]:
    """The names of the notify signals that fire from now on."""
    names = [
        name
        for name in dir(instruments)
        if name.endswith("Changed") and name not in ("objectNameChanged",)
    ]
    fired: list[str] = []
    for name in names:
        getattr(instruments, name).connect(lambda *_, n=name: fired.append(n))
    return fired


def shown_instruments(instruments_set: Set, fake_live: FakeFactory) -> Any:
    view = blank_view(
        instruments=(instrument(),),
        roles=(role(walk=None),),
        ready=True,
        next="",
        waiting=(),
    )
    fake_live.setup = lambda live: setattr(live, "current", view)
    enter_project(instruments_set)
    until(
        lambda: (
            instruments_set.instruments.active
            and instruments_set.instruments.instruments
        ),
        what="the view",
    )
    return fake_live.live


CHANGES = [
    (
        "instruments",
        lambda v: replace(v, instruments=(instrument(state="not responding"),)),
        # the channel is no longer on a connected instrument: zero can not act
        [
            "canZeroChanged",
            "instrumentsChanged",
            "readyChanged",
            "statusItemsChanged",
            "todoChanged",
            "waitingChanged",
        ],
    ),
    (
        "ready",
        lambda v: replace(v, ready=False, waiting=(Problem("zeroing"),)),
        ["readyChanged", "todoChanged", "waitingChanged"],
    ),
]


@pytest.mark.parametrize(("what", "change", "expected"), CHANGES)
def test_a_change_of_the_view_says_only_what_it_changed(
    instruments_set: Set,
    fake_live: FakeFactory,
    what: str,
    change: Any,
    expected: list[str],
) -> None:
    live = shown_instruments(instruments_set, fake_live)
    fired = spy(instruments_set.instruments)
    live.current = change(live.current)
    threading.Thread(target=live.fire, args=(what,)).start()
    until(lambda: len(fired) >= len(expected), what="the change")
    assert sorted(fired) == sorted(expected)
    live.fire(what)  # the same view again: nothing to say
    until(lambda: True)
    assert sorted(fired) == sorted(expected)


def test_every_code_the_instruments_maps_to_has_its_words() -> None:
    """The header's and the cards' codes are chosen in a table, not written as `Problem("...")`,
    so the catalog test cannot find them."""
    from nanoapp_core.problems import CODES

    from nanoapp.bridges.instruments.readiness import _WAITING

    assert {*_WAITING.values()} <= CODES
