"""The bench bridge, the last round: what a driver needs, since when a state holds, zero and away from
zero decided in Python, the simulated tag on choices, looking at the plugin folders again, the first
bench of a new project and readings that stop with the project."""

import threading
from dataclasses import replace
from typing import Any

import pytest
from nanoapp_core.live.views import (
    InstrumentView,
    NotSafe,
    RoleView,
)
from nanoapp_core.search import DriverInfo
from nanoapp_sdk.problem import Problem

from nanoapp.bridges.bench.convert import convert
from tests.bridges_support import (
    FakeFactory,
    Set,
    enter_project,
    settle,
    until,
)
from tests.bridges.test_bridges_bench_view import instrument as view_instrument
from tests.bridges.test_bridges_bench_view import role as view_role
from tools.fakes.bench import blank_view

pytest_plugins = ("tests.bridges_support",)


def instrument(**changes: Any) -> InstrumentView:
    return view_instrument(**{"simulated": False, "identity": None, **changes})


def role(
    name: str = "gate", channel: str | None = "smu1:a", **changes: Any
) -> RoleView:
    return view_role(
        name=name, channel=channel, **{"walk": None, "output": None, **changes}
    )


def shown(bench_set: Set, fake_live: FakeFactory, **view: Any) -> Any:
    """The bench open on a fake live showing `view`; the live bench."""
    first = blank_view(ready=True, next="", waiting=(), **view)
    fake_live.setup = lambda live: setattr(live, "current", first)
    enter_project(bench_set)
    until(lambda: bench_set.bench.active, what="the bench")
    return fake_live.live


def show(live: Any, **view: Any) -> None:
    """Make the live bench say `view` and let the bridge take it in."""
    live.current = replace(live.current, **view)
    live.fire()
    settle()


# What a driver needs.


@pytest.mark.parametrize(
    ("text", "need"),
    [
        ("NI-VISA", {"name": "NI-VISA", "why": "", "url": ""}),
        (
            "NI-VISA: the vendor driver (https://ni.com/visa)",
            {
                "name": "NI-VISA",
                "why": "the vendor driver",
                "url": "https://ni.com/visa",
            },
        ),
        (
            "Lib: needs v2: see (the manual) first",
            {"name": "Lib", "why": "needs v2: see (the manual) first", "url": ""},
        ),
        ("Lib (https://x.org/a)", {"name": "Lib", "why": "", "url": "https://x.org/a"}),
    ],
)
def test_what_a_driver_needs_comes_as_name_why_and_url(
    text: str, need: dict[str, str]
) -> None:
    view = blank_view(
        instruments=(instrument(needs=(text,)),),
        drivers=(DriverInfo("p", "d", "D", (), (), False, True, None, (text,)),),
    )
    data = convert(view, {}, {})
    assert data["instruments"][0]["needs"] == [need]
    assert data["drivers"][0]["needs"] == [need]


def test_a_driver_that_needs_nothing_says_an_empty_list() -> None:
    data = convert(blank_view(instruments=(instrument(),)), {}, {})
    assert data["instruments"][0]["needs"] == []


# Since when.


def test_since_is_when_the_bridge_first_saw_the_state(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    now = [100.0]
    bench_set.context.clock = lambda: now[0]
    live = shown(bench_set, fake_live, instruments=(instrument(state="preparing"),))
    bench = bench_set.bench
    assert bench.instruments[0]["since"] == 100.0 and bench.now() == 100.0
    now[0] = 105.0  # the same state seen again: the time does not move
    show(live, roles=(role(),))
    assert bench.instruments[0]["since"] == 100.0
    show(live, instruments=(instrument(state="connected"),))
    assert bench.instruments[0]["since"] == 105.0
    now[0] = 110.0
    show(live, instruments=(instrument(state="preparing"),))
    assert bench.instruments[0]["since"] == 110.0
    assert bench.now() == 110.0


def test_since_is_kept_per_instrument_and_forgotten_with_the_bench(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    now = [10.0]
    bench_set.context.clock = lambda: now[0]
    live = shown(bench_set, fake_live, instruments=(instrument(state="preparing"),))
    now[0] = 20.0
    other = instrument(name="smu2", state="preparing")
    show(live, instruments=(instrument(state="preparing"), other))
    assert [i["since"] for i in bench_set.bench.instruments] == [10.0, 20.0]
    left: list[int] = []
    bench_set.bench.left.connect(lambda: left.append(1))
    bench_set.bench.leave()
    until(lambda: left, what="left")
    assert bench_set.bench.instruments == []


# Zero and away from zero.


def test_zero_can_act_only_with_a_bound_channel_on_a_connected_instrument() -> None:
    def can(view: Any) -> bool:
        return convert(view, {}, {})["canZero"]

    assert can(blank_view(instruments=(instrument(),), roles=(role(),)))
    assert not can(blank_view(instruments=(instrument(),), roles=(role(channel=None),)))
    assert not can(blank_view(roles=(role(),)))  # the instrument is gone
    for state in ("not reachable", "not responding", "connecting", "preparing"):
        assert not can(
            blank_view(instruments=(instrument(state=state),), roles=(role(),))
        )
    # one connected owner is enough
    view = blank_view(
        instruments=(instrument(), instrument(name="smu2", state="not reachable")),
        roles=(role(), role("drain", "smu2:a")),
    )
    assert can(view)
    assert not can(blank_view())


# The simulated tag on a channel choice.


# Looking at the plugin folders again.


def test_reload_opens_the_bench_again_through_the_gate(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    shown(bench_set, fake_live)
    bench = bench_set.bench
    first = fake_live.live
    bench.reload()
    until(lambda: len(fake_live.made) == 2 and bench.active, what="a second bench")
    assert first.closed.is_set() and first.called("zero")  # zeroed, then closed
    assert fake_live.made[1].called("open") == [()]
    assert bench_set.shell.project != ""  # the project was not left


def test_reload_does_not_replace_a_way_out_that_waits(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    shown(bench_set, fake_live)
    live = fake_live.live
    live.zero_gate = threading.Event()
    bench = bench_set.bench
    bench.leave()
    until(lambda: bench.closing, what="closing")
    bench.reload()
    live.zero_gate.set()
    until(lambda: bench_set.shell.project == "" and not bench.active, what="left")
    assert len(fake_live.made) == 1


def test_reload_does_nothing_while_stuck(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = shown(bench_set, fake_live)
    live.zero_not_safe = (
        NotSafe("gate", "smu1:a", Problem("driver-said", {"detail": "failed"})),
    )
    bench = bench_set.bench
    stuck: list[int] = []
    bench.leaveStuck.connect(lambda: stuck.append(1))
    bench.leave()
    until(lambda: stuck, what="stuck")
    bench.reload()
    settle()
    assert bench.stuck and len(fake_live.made) == 1


def test_reload_tries_again_after_a_failed_open(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    counted: list[int] = []

    def setup(live: Any) -> None:
        counted.append(1)
        if len(counted) == 1:
            live.open_error = RuntimeError("no plugins")

    fake_live.setup = setup
    enter_project(bench_set)
    bench = bench_set.bench
    until(
        lambda: any(p["code"] == "open-failed" for p in bench.problems),
        what="the failure",
    )
    bench.reload()
    until(lambda: bench.active, what="the second try")
    assert bench.problems == [] and len(fake_live.made) == 2


# The first bench of a new project.


def enter_and_leave(bench_set: Set, name: str) -> None:
    bridge = bench_set.bench
    enter_project(bench_set, name)
    until(lambda: bridge.active, what=f"{name} open")
    left: list[int] = []
    bridge.left.connect(lambda: left.append(1))
    bridge.leave()
    until(lambda: left, what=f"{name} left")
    bridge.left.disconnect()


def test_a_project_inside_a_project_is_refused(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    enter_and_leave(bench_set, "a")
    assert not bench_set.shell.chooseProject("a/c")


def test_lent_mirrors_the_core_view_and_says_when_it_changes(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    assert convert(blank_view(), {}, {})["lent"] is False
    assert convert(blank_view(lent=True), {}, {})["lent"] is True
    live = shown(bench_set, fake_live, instruments=(instrument(),), roles=(role(),))
    bench = bench_set.bench
    assert bench.lent is False
    told: list[int] = []
    bench.lentChanged.connect(lambda: told.append(1))
    show(live, lent=True)
    assert told and bench.lent is True
    show(live, lent=False)
    assert bench.lent is False and len(told) == 2
