"""The bench bridge, the last round: what a driver needs, since when a state holds, zero and away from
zero decided in Python, the simulated tag on choices, looking at the plugin folders again, the first
bench of a new project and readings that stop with the project."""

import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from core_support import live as core_live
from nanoapp_core.live.views import (
    Choice,
    InstrumentView,
    LimitView,
    NotSafe,
    ReadingView,
    RoleView,
    SettingView,
)
from nanoapp_core.search import DriverInfo
from nanoapp_sdk.problem import Problem
from PySide6.QtCore import QTimer

from nanoapp.bridges.bench.convert import convert
from tests.bridges_support import (
    FakeFactory,
    Set,
    act,
    enter_project,
    real_factory,
    settle,
    until,
)
from tools.fakes.bench import blank_view
from tests.bridges_support import make_user

pytest_plugins = ("tests.bridges_support",)


def instrument(**changes: Any) -> InstrumentView:
    base = InstrumentView(
        name="smu1",
        driver="sim-source-meter",
        driver_name="Simulated source meter",
        address="SIM::1",
        simulated=False,
        state="connected",
        reason=None,
        identity=None,
        channels=("smu1:a", "smu1:b"),
        in_use=True,
        problem=None,
    )
    return replace(base, **changes)


def role(
    name: str = "gate", channel: str | None = "smu1:a", **changes: Any
) -> RoleView:
    base = RoleView(
        name=name,
        kind="SourceMeter",
        needed_by=(),
        channel=channel,
        choices=(
            Choice("smu1:a", "smu1", "a", None),
            Choice("smu1:b", "smu1", "b", None),
        ),
        missing=None,
        limits=(LimitView("max_voltage", "V", 25.0),),
        limits_state="set",
        accepted=False,
        warning_remaining=None,
        readings=(ReadingView("voltage", "V", 0.0, 1_700_000_001.0),),
        setting=SettingView("voltage", "V"),
        can_set=True,
        cannot_set_why=None,
        walk=None,
        output=None,
    )
    return replace(base, **changes)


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


def test_the_bridge_passes_the_needs_on(bench_set: Set, fake_live: FakeFactory) -> None:
    text = "NI-VISA: the vendor driver (https://ni.com/visa)"
    shown(
        bench_set,
        fake_live,
        instruments=(instrument(state="not reachable", needs=(text,)),),
        drivers=(DriverInfo("p", "d", "D", (), (), False, True, None, (text,)),),
    )
    want = [
        {"name": "NI-VISA", "why": "the vendor driver", "url": "https://ni.com/visa"}
    ]
    assert bench_set.bench.instruments[0]["needs"] == want
    assert bench_set.bench.drivers[0]["needs"] == want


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


@pytest.mark.parametrize(
    ("output", "away"),
    [(None, False), (0.0, False), (2.0, True), (-0.5, True), (0.0004, True)],
)
def test_a_role_is_away_from_zero_by_the_core_not_by_the_text(
    output: float | None, away: bool
) -> None:
    (one,) = convert(blank_view(roles=(role(output=output),)), {}, {})["roles"]
    assert one["away"] is away
    if output == 0.0004:  # the text reads "0.000": only the core's number says it
        assert one["output"]["value"] == "0.000"


def test_the_can_zero_property_says_when_it_changes(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = shown(bench_set, fake_live, instruments=(instrument(),), roles=(role(),))
    bench = bench_set.bench
    assert bench.canZero is True
    told: list[int] = []
    bench.canZeroChanged.connect(lambda: told.append(1))
    show(live, instruments=(instrument(state="not reachable"),))
    assert told
    assert bench.canZero is False


# The simulated tag on a channel choice.


def test_a_choice_knows_whether_its_instrument_is_simulated() -> None:
    view = blank_view(
        instruments=(instrument(simulated=True), instrument(name="smu2")),
        roles=(
            role(
                choices=(
                    Choice("smu1:a", "smu1", "a", None),
                    Choice("smu2:a", "smu2", "a", None),
                    Choice("smu3:a", "smu3", "a", None),
                )
            ),
        ),
    )
    (one,) = convert(view, {}, {})["roles"]
    assert [c["simulated"] for c in one["choices"]] == [True, False, False]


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


def test_reload_without_a_project_does_nothing(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    bench_set.bench.reload()
    settle()
    assert fake_live.made == [] and not bench_set.bench.active


# The first bench of a new project.


def seeds(fake_live: FakeFactory) -> list[Path]:
    return [Path(p) for p in fake_live.live.kwargs["seed"]]


def enter_and_leave(bench_set: Set, name: str) -> None:
    bridge = bench_set.bench
    enter_project(bench_set, name)
    until(lambda: bridge.active, what=f"{name} open")
    left: list[int] = []
    bridge.left.connect(lambda: left.append(1))
    bridge.leave()
    until(lambda: left, what=f"{name} left")
    bridge.left.disconnect()


def test_the_first_project_has_nothing_to_seed_from(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    enter_project(bench_set, "first")
    until(lambda: bench_set.bench.active, what="open")
    assert seeds(fake_live) == []


def test_a_new_project_is_seeded_from_the_users_last_project(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    enter_and_leave(bench_set, "a")
    enter_project(bench_set, "b")  # not below "a": only the user's last project is left
    until(lambda: bench_set.bench.active, what="b open")
    user = bench_set.context.data_folder.user(bench_set.shell.user)
    path = bench_set.context.data_folder.bench_path
    assert seeds(fake_live) == [path(user, "a")]


def test_a_project_inside_a_project_is_refused(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    enter_and_leave(bench_set, "a")
    assert not act(bench_set.shell, "chooseProject", path="a/c")["ok"]
    assert seeds(fake_live) == []


def test_a_seeded_project_takes_the_limits_of_the_bench_it_came_from(
    bench_set: Set, tmp_path: Path, worker_token: str
) -> None:
    """On the real bench (not the fake): the parent's bench file is what the new project starts with."""
    from nanoapp_core import bench as bench_module
    from nanoapp_core.settings import instruments_path

    (tmp_path / "m1").mkdir()
    bench_module.save_instruments(
        instruments_path(bench_set.context.folders.settings),
        {"m1": core_live.instrument(tmp_path, "m1")},
    )
    bench_set.context.live_factory = real_factory()
    bridge = bench_set.bench
    data_folder = bench_set.context.data_folder
    assert bench_set.shell.chooseUser(make_user(bench_set, "u"))
    user = data_folder.user(bench_set.shell.user)
    limits = {"max_voltage": 7.0, "max_step": 0.25, "step_delay": 0.02}
    bench_module.save_project(
        data_folder.bench_path(user, "a"),
        bench_module.ProjectBench({"gate": bench_module.ProjectRole("m1:a", limits)}),
    )
    enter_and_leave(bench_set, "a")
    enter_project(bench_set, "b")
    until(lambda: bridge.active, what="b open")
    child = data_folder.bench_path(user, "b")
    until(child.exists, what="the seeded bench file")
    assert bench_module.load_project(child).roles["gate"].limits == limits
    gate = next(r for r in bridge.roles if r["name"] == "gate")
    assert gate["channel"] == "m1:a"
    assert gate["limitsState"] == "set"
    left: list[int] = []
    bridge.left.connect(lambda: left.append(1))
    bridge.leave()
    until(lambda: left, what="left")


# Readings stop once the project is left (the real bench).


def test_no_reading_arrives_once_the_project_is_left(
    bench_set: Set, tmp_path: Path, worker_token: str
) -> None:
    from nanoapp_core import bench as bench_module
    from nanoapp_core.live import LiveBench
    from nanoapp_core.settings import instruments_path

    calls: list[float] = []
    late: list[
        Any
    ] = []  # the callback the bridge gave the core: what a late reading would call

    def make(**options: Any) -> Any:
        inner = options["on_change"]
        late.append(inner)

        def counted(parts: Any) -> None:
            calls.append(time.monotonic())
            inner(parts)

        return LiveBench(**{**options, "on_change": counted})

    (tmp_path / "m1").mkdir()
    bench_module.save_instruments(
        instruments_path(bench_set.context.folders.settings),
        {"m1": core_live.instrument(tmp_path, "m1")},
    )
    factory = real_factory()
    factory.make = make
    bench_set.context.live_factory = factory
    enter_project(bench_set)
    bridge = bench_set.bench
    until(lambda: bridge.active, what="the bench")
    bridge.bind("gate", "m1:a")
    until(
        lambda: bridge.instruments and bridge.instruments[0]["state"] == "connected",
        what="the connection",
    )
    before = len(calls)
    until(lambda: len(calls) >= before + 3, what="readings arriving")
    changed: list[int] = []
    left: list[int] = []
    bridge.left.connect(lambda: left.append(1))
    bridge.leave()
    until(lambda: left, what="left")
    bridge.rolesChanged.connect(lambda: changed.append(1))
    seen = len(calls)
    # A reading that was already on its way when the project was left: the core's callback, called
    # from another thread now. The bridge must drop it; a marker posted after it tells us the
    # event loop has delivered whatever the call queued, with no waiting on the clock.
    late_call = threading.Thread(target=late[0], args=(frozenset({"roles"}),))
    late_call.start()
    late_call.join(timeout=10)
    assert not late_call.is_alive()
    marked: list[int] = []
    QTimer.singleShot(0, lambda: marked.append(1))
    until(lambda: marked, what="the late call delivered")
    settle()
    assert changed == [] and bridge.roles == []
    assert len(calls) == seen  # and the core itself called no more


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
