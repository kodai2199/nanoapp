"""The bench bridge, view: every field of the core's view as plain data, only what changed."""

import math
import threading
import time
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
from nanoapp_core.problems import short, words
from nanoapp_sdk.problem import Problem

from nanoapp.bridges.base import said
from nanoapp.bridges.bench.convert import convert
from nanoapp.bridges.bench.words import short_number
from nanoapp_core.numbers import DASH, reading_parts
from tests.bridges_support import FakeFactory, Set, enter_project, until
from tools.fakes.bench import blank_view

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


def test_the_formatter_never_uses_a_comma() -> None:
    assert "," not in "".join(
        sum((list(reading_parts(v, "A")) for v in (1.5e-3, 2.5)), [])
    )


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (25.0, "25"),
        (0.01, "0.01"),
        (1.0, "1"),
        (0.001, "0.001"),
        (2.5, "2.5"),
        (-5.0, "-5"),
        (1e22, "1e+22"),
        (1e-05, "0.00001"),
        (1.5e-07, "0.00000015"),
        (1e-09, "0.000000001"),
        (1e-10, "1e-10"),
        (123456789.5, "123456789.5"),
        (1e16, "1e+16"),
        (2e-05, "0.00002"),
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
        needed_by=("transfer-curve",),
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
    shown = convert(blank_view(instruments=items), {}, {})
    assert [(i["state"], i["status"]) for i in shown["instruments"]] == states
    assert shown["instruments"][3] == {
        "name": "i3",
        "driverName": "Simulated source meter",
        "address": "SIM::1",
        "simulated": True,
        "status": "ok",
        "state": "connected",
        "reason": {},
        "identity": "Sim 1",
        "channels": ["smu1:a", "smu1:b"],
        "channelKinds": [],
        "inUse": False,
        "problem": {},
        "needs": [],
    }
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
    (one,) = convert(blank_view(instruments=(sick,)), {}, {})["instruments"]
    assert (one["reason"]["code"], one["reason"]["facts"]) == (
        "connect-timeout",
        {"seconds": 3.0},
    )
    assert one["reason"]["words"] == words(sick.reason)
    assert one["reason"]["short"] == short(sick.reason)
    assert one["problem"]["code"] == "wrong-system"
    assert one["problem"]["facts"] == {
        "plugin": "ghost",
        "system": "linux",
        "systems": [],
    }
    assert one["problem"]["words"]["en"].startswith("ghost is not made for Linux")


def test_the_roles() -> None:
    (shown,) = convert(blank_view(roles=(role(),)), {}, {})["roles"]
    stamp = time.strftime("%H:%M:%S", time.localtime(1_700_000_001.0))
    assert shown == {
        "name": "gate",
        "role": "gate",
        "index": -1,
        "label": "gate",
        "kind": "SourceMeter",
        "kindLabel": "SourceMeter",
        "neededBy": ["transfer-curve"],
        "onlyFor": [],
        "channel": "smu1:a",
        "choices": [
            {
                "value": "smu1:a",
                "instrument": "smu1",
                "channel": "a",
                "takenBy": "gate",
                "simulated": False,
            },
            {
                "value": "smu1:b",
                "instrument": "smu1",
                "channel": "b",
                "takenBy": "",
                "simulated": False,
            },
        ],
        "missing": {},
        "cannotSet": {},
        "limits": [
            {
                "name": "max_voltage",
                "unit": "V",
                "label": "",
                "text": "25",
                "error": {},
                "good": "25",
                "fromFile": False,
            },
            {
                "name": "max_step",
                "unit": "V",
                "label": "",
                "text": "",
                "error": {},
                "good": "",
                "fromFile": False,
            },
        ],
        "limitsState": "incomplete",
        "accepted": False,
        "warningRemaining": -1,
        "readings": [
            {"name": "voltage", "value": "0.100", "unit": "V", "set": True},
            {"name": "current", "value": "48.3", "unit": "nA", "set": False},
        ],
        "readingsSi": [
            {"name": "voltage", "value": "0.100", "unit": "V", "label": ""},
            {"name": "current", "value": "48.3", "unit": "nA", "label": ""},
        ],
        "readAt": stamp,
        "canSet": True,
        "cannotSetWhy": "",
        "setText": "",
        "setError": {},
        "walking": True,
        "away": True,
        "zero": 0.0,
        "kept": None,
        "keepOnly": False,
        "atEnds": [],
        "output": {"value": "1.500", "unit": "V"},
        "walkTarget": "2",
        "walkRemaining": 0,
    }


def test_a_role_with_nothing_bound_or_missing() -> None:
    bare = role(
        channel=None,
        missing=("not-on-this-pc", "smu9"),
        readings=(ReadingView("voltage", "V", None, None),),
        can_set=False,
        cannot_set_why="not-bound",
        walk=None,
        setting=None,
        output=None,
        limits=(),
        limits_state="not-needed",
        accepted=True,
    )
    (shown,) = convert(blank_view(roles=(bare,)), {}, {})["roles"]
    assert shown["channel"] == "" and shown["walking"] is False
    assert shown["walkTarget"] == "" and shown["readAt"] == ""
    assert (shown["missing"]["code"], shown["missing"]["facts"]) == (
        "not-on-this-pc",
        {"instrument": "smu9"},
    )
    assert (
        shown["cannotSet"] == shown["missing"]
    )  # nothing is set on a channel that is not there
    assert (shown["canSet"], shown["cannotSetWhy"]) == (False, "not-bound")
    assert shown["readings"] == [
        {"name": "voltage", "value": DASH, "unit": "V", "set": False}
    ]
    assert shown["limits"] == [] and shown["accepted"] is True
    # nothing set by hand yet; the kind declares no unit, so none is shown
    assert shown["output"] == {"value": DASH, "unit": ""}


@pytest.mark.parametrize(
    ("remaining", "shown"),
    [(None, -1), (10.0, 10), (9.01, 10), (9.0, 9), (0.4, 1), (0.0, 0), (-0.2, 0)],
)
def test_the_warning_counts_whole_seconds_rounded_up(
    remaining: Any, shown: int
) -> None:
    (one,) = convert(blank_view(roles=(role(warning_remaining=remaining),)), {}, {})[
        "roles"
    ]
    assert one["warningRemaining"] == shown


def test_typed_text_stands_in_for_the_value_until_it_is_valid() -> None:
    typed = {("gate", "max_step"): ("abc", Problem("invalid", {"reason": "other"}))}
    sets = {"gate": ("2,x", Problem("beyond-limit", {"value": 25.0}))}
    (one,) = convert(blank_view(roles=(role(),)), typed, sets)["roles"]
    assert one["limits"][1] == {
        "name": "max_step",
        "unit": "V",
        "label": "",
        "text": "abc",
        "error": said(Problem("invalid", {"reason": "other"})),
        "good": "",
        "fromFile": False,
    }
    assert one["limits"][0]["text"] == "25"
    assert (one["setText"], one["setError"]) == ("2,x", said(sets["gate"][1]))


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
            Problem("damaged-bench", {"moved": "/x/bench.toml.damaged"}),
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
    shown = convert(view, {}, {})
    assert shown["ready"] is True and shown["todo"] == {
        "code": "choose-channel",
        "name": "gate",
    }
    assert [(w["code"], w["facts"]) for w in shown["waiting"]] == [
        ("no-instrument", {}),
        ("no-channel", {}),
        ("not-connected", {"instrument": "smu1"}),
        ("connecting", {"instrument": "smu2"}),
        ("no-limits", {"role": "gate"}),
        ("limits-incomplete", {"role": "drain"}),
        ("zeroing", {}),
        ("paused", {}),
        ("missing", {"role": "gate", "instrument": "smu9"}),
        ("not-safe", {"role": "drain"}),
    ]
    # the header's words: the roles as the screen names them, and why an instrument is missing
    assert [w["words"]["en"] for w in shown["waiting"]][4:] == [
        "gate has no limits",
        "drain: limits incomplete",
        "bringing outputs to zero",
        "paused for a run",
        "gate: smu9 is not on this PC",
        "drain is not at zero",
    ]
    assert [(p["code"], p["facts"]) for p in shown["problems"]] == [
        ("damaged-bench", {"moved": "/x/bench.toml.damaged"}),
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
    running = convert(blank_view(zero=ZeroView("running")), {}, {})
    assert running["zeroing"] is True and running["notSafe"] == []


def test_search_and_drivers() -> None:
    view = blank_view(
        instruments=(instrument(),),
        search=SearchView(
            True,
            found=(
                Found("p", "sim-source-meter", "Sim", "SIM::1", "one", True),
                Found("p", "sim-source-meter", "Sim", "SIM::2", None, False),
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
    shown = convert(view, {}, {})
    assert shown["searching"] is True
    assert shown["found"] == [
        {"driver": "sim-source-meter", "driverName": "Sim", "address": "SIM::1",
         "description": "one", "simulated": True, "known": True},
        {"driver": "sim-source-meter", "driverName": "Sim", "address": "SIM::2",
         "description": "", "simulated": False, "known": False},
    ]  # fmt: skip
    assert shown["searched"] == [
        {
            "driverName": "Sim",
            "outcome": "found",
            "problem": {},
        }
    ]
    assert [
        (d["driver"], d["name"], d["canSearch"], d["needs"]) for d in shown["drivers"]
    ] == [
        ("sim-source-meter", "Sim", True, [{"name": "lib", "why": "", "url": ""}]),
        ("q", "Q", False, []),
    ]
    assert shown["drivers"][0]["problem"] == {}
    assert shown["drivers"][1]["problem"]["code"] == "wrong-system"


def spy(bench: Any) -> list[str]:
    """The names of the notify signals that fire from now on."""
    names = [
        name
        for name in dir(bench)
        if name.endswith("Changed") and name not in ("objectNameChanged",)
    ]
    fired: list[str] = []
    for name in names:
        getattr(bench, name).connect(lambda *_, n=name: fired.append(n))
    return fired


def shown_bench(bench_set: Set, fake_live: FakeFactory) -> Any:
    view = blank_view(
        instruments=(instrument(),),
        roles=(role(walk=None),),
        ready=True,
        next="",
        waiting=(),
    )
    fake_live.setup = lambda live: setattr(live, "current", view)
    enter_project(bench_set)
    until(lambda: bench_set.bench.active and bench_set.bench.roles, what="the view")
    return fake_live.live


def test_the_properties_show_the_view_once_open(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    shown_bench(bench_set, fake_live)
    bench = bench_set.bench
    assert bench.ready is True and bench.todo == {"code": "set-limits", "name": "gate"}
    assert [i["name"] for i in bench.instruments] == ["smu1"]
    assert [r["name"] for r in bench.roles] == ["gate"]
    assert [s["name"] for s in bench.statusItems] == ["smu1"]
    assert bench.waiting == [] and bench.problems == [] and bench.drivers == []
    assert bench.searching is False and bench.found == [] and bench.searched == []
    assert bench.zeroing is False and bench.notSafe == []


def test_a_reading_tick_re_emits_the_roles_and_nothing_else(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = shown_bench(bench_set, fake_live)
    fired = spy(bench_set.bench)
    (current,) = live.current.roles
    ticked = replace(
        current, readings=(ReadingView("voltage", "V", 0.2, 1_700_000_005.0),)
    )
    live.current = replace(live.current, roles=(ticked,))
    threading.Thread(target=live.fire, args=("readings",)).start()
    until(lambda: fired, what="rolesChanged")
    assert fired == ["rolesChanged"]
    assert bench_set.bench.roles[0]["readings"][0]["value"] == "0.200"
    live.fire("readings")  # the same view again: nothing to say
    until(lambda: True)
    assert fired == ["rolesChanged"]


def test_an_instrument_change_says_instruments_and_status_items(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = shown_bench(bench_set, fake_live)
    fired = spy(bench_set.bench)
    live.current = replace(
        live.current, instruments=(instrument(state="not responding"),)
    )
    threading.Thread(target=live.fire, args=("instruments",)).start()
    until(lambda: len(fired) >= 2, what="the change")
    # the channel is no longer on a connected instrument: zero can not act
    assert sorted(fired) == [
        "canZeroChanged",
        "instrumentsChanged",
        "statusItemsChanged",
        "stepsChanged",
        "todoChanged",
    ]
    assert bench_set.bench.statusItems[0]["status"] == "bad"


def test_ready_and_waiting_each_alone(bench_set: Set, fake_live: FakeFactory) -> None:
    live = shown_bench(bench_set, fake_live)
    fired = spy(bench_set.bench)
    live.current = replace(live.current, ready=False, waiting=(Problem("zeroing"),))
    threading.Thread(target=live.fire, args=("ready",)).start()
    until(lambda: len(fired) >= 2, what="the change")
    assert sorted(fired) == ["readyChanged", "waitingChanged"]


def test_while_a_run_has_the_bench_the_set_reading_is_what_the_run_sent() -> None:
    """The readings stop with the loan; the output (what the run last set) is the truth, and
    the one source of every surface: the set reading says it, the measured one stays."""
    held = role(walk=None)  # reads voltage 0.1, output 1.5
    free = convert(blank_view(roles=(held,)), {}, {})["roles"][0]
    assert free["readings"][0]["value"] == "0.100", "not lent: the instrument's reading"
    lent = convert(blank_view(roles=(held,), lent=True), {}, {})["roles"][0]
    assert lent["readings"][0] == {
        "name": "voltage",
        "value": "1.500",
        "unit": "V",
        "set": True,
    }
    assert lent["readingsSi"][0]["value"] == "1.500"
    assert lent["readings"][1] == free["readings"][1], "the measured one stays"
    assert lent["output"] == free["output"]
    unset = convert(blank_view(roles=(replace(held, output=None),), lent=True), {}, {})
    assert unset["roles"][0]["readings"][0]["value"] == "0.100", "nothing sent yet"


def test_every_code_the_bench_maps_to_has_its_words() -> None:
    """The header's and the cards' codes are chosen in a table, not written as `Problem("...")`,
    so the catalog test cannot find them."""
    from nanoapp_core.problems import CODES

    from nanoapp.bridges.bench.convert import _CANNOT_SET
    from nanoapp.bridges.bench.readiness import _WAITING

    assert {*_WAITING.values(), *_CANNOT_SET.values()} <= CODES
