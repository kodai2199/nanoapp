"""The instruments bridge on the real live instruments: the simulated source meter and the file source meter."""

from dataclasses import replace
from pathlib import Path
from typing import Any

from core_support import filemeter, live as core_live
from nanoapp_core import instrument_files
from nanoapp_core.settings import instruments_path

from tests.bridges.instruments_roles_support import bind, held, reading, refusal
from tests.bridges_support import (
    Set,
    enter_project,
    real_factory,
    settle,
    until,
    gone,
)

pytest_plugins = ("tests.bridges_support",)

LIMITS = {"max_voltage": "10", "max_step": "0.5", "step_delay": "0.01"}


def simulated_instruments(bridges: Set) -> Any:
    bridges.context.settings = replace(bridges.context.settings, simulated=True)
    bridges.context.live_factory = real_factory()
    enter_project(bridges)
    bridge = bridges.instruments
    until(lambda: bridge.active, what="the instruments")
    return bridge


def live_pids(bridges: Set) -> list[int]:
    """The worker processes the live instruments report now (the real core's, on every system)."""
    return list(bridges.context.live_factory.live.pids())


def set_limits(bridge: Any, *names: str) -> None:
    for name in names:
        for limit, text in LIMITS.items():
            instrument, channel = name.split(":")
            bridge.setChannelLimit(instrument, channel, limit, text)


def test_the_simulated_meter_from_nothing_to_a_walk_and_a_clean_leave(
    instruments_set: Set, worker_token: str
) -> None:
    bridge = simulated_instruments(instruments_set)
    left: list[int] = []
    bridge.left.connect(lambda: left.append(1))
    assert bridge.todo["code"] == "add-instrument" and not bridge.ready
    assert any(d["driver"] == "sim-source-meter" for d in bridge.drivers)
    name = bridge.suggestName("sim-source-meter")
    assert name == "smu1"
    bridge.addInstrument(name, "sim-source-meter", "SIM::1")
    assert bridge.instruments[0]["simulated"] is True
    bind(bridge, "gate", "smu1:a")
    bind(bridge, "drain", "smu1:b")
    until(lambda: bridge.instruments[0]["state"] == "connected", what="the connection")
    set_limits(bridge, "smu1:a", "smu1:b")
    until(lambda: bridge.ready, what="ready")
    assert bridge.todo["code"] == "experiments"
    until(
        lambda: held(bridge, "smu1:a").limits and held(bridge, "smu1:b").limits,
        what="the limits",
    )
    assert held(bridge, "smu1:a").limits[0].value == 10.0
    until(lambda: reading(bridge, "smu1:a").value is not None, what="a reading")
    assert reading(bridge, "smu1:a").unit == "V"
    assert reading(bridge, "smu1:a", "current").unit.endswith("A")
    assert refusal(bridge, "walks.set", "smu1:a", "2") is None
    until(lambda: reading(bridge, "smu1:a").value == 2.0, what="the walk to 2 V")
    until(lambda: held(bridge, "smu1:a").walk is None, what="the walk end")
    assert refusal(bridge, "walks.set", "smu1:a", "30").code == "beyond-limit"
    assert refusal(bridge, "walks.set", "smu1:a", "abc").code == "invalid"
    pids = live_pids(instruments_set)
    assert pids  # a worker is running for the simulated meter
    bridge.leave()
    until(lambda: left, what="left")
    assert instruments_set.shell.project == "" and not bridge.active
    assert gone(pids)


def file_instruments(bridges: Set, tmp_path: Path) -> tuple[Any, Path]:
    folder = tmp_path / "m1"
    folder.mkdir()
    instrument_files.save_instruments(
        instruments_path(bridges.context.folders.settings),
        {"m1": core_live.instrument(tmp_path, "m1")},
    )
    bridges.context.live_factory = real_factory()
    enter_project(bridges)
    bridge = bridges.instruments
    until(lambda: bridge.active, what="the instruments")
    bind(bridge, "gate", "m1:a")
    until(lambda: bridge.instruments and bridge.instruments[0]["state"] == "connected")
    set_limits(bridge, "m1:a")
    return bridge, folder


def test_quitting_with_a_channel_at_two_volts_returns_it_to_zero(
    instruments_set: Set, tmp_path: Path, worker_token: str
) -> None:
    from nanoapp import app
    from nanoapp.bridges import Bridges, Experiments, Queue, Run, Runs

    bridge, folder = file_instruments(instruments_set, tmp_path)
    until(lambda: held(bridge, "m1:a").can_set, what="can set")
    assert refusal(bridge, "walks.set", "m1:a", "2") is None
    until(lambda: reading(bridge, "m1:a").value == 2.0, what="2 V")
    assert filemeter.last(folder)["a"] == 2.0
    runs = Runs(instruments_set.context, instruments_set.shell)
    experiments = Experiments(instruments_set.context, instruments_set.shell, bridge)
    run = Run(instruments_set.context, instruments_set.shell, bridge, experiments, runs)
    made = Bridges(
        instruments_set.shell,
        instruments_set.users,
        instruments_set.projects,
        instruments_set.settings,
        instruments_set.language,
        instruments_set.finder,
        bridge,
        runs,
        experiments,
        run,
        Queue(instruments_set.context, instruments_set.shell, bridge, experiments, run),
    )
    running = app.Running(None, _Engine(), made, None)
    pids = live_pids(instruments_set)
    assert pids
    running.close()
    assert filemeter.last(folder)["a"] == 0.0
    assert gone(pids)


def test_a_first_zero_that_fails_keeps_the_instruments_and_the_second_one_leaves(
    instruments_set: Set, tmp_path: Path, worker_token: str
) -> None:
    """The real core: the driver cannot set the voltage; the instruments stay open and connected
    (the workers live) until a second zero works; then it closes and the channel is at zero."""
    bridge, folder = file_instruments(instruments_set, tmp_path)
    until(lambda: held(bridge, "m1:a").can_set, what="can set")
    assert refusal(bridge, "walks.set", "m1:a", "2") is None
    until(lambda: reading(bridge, "m1:a").value == 2.0, what="2 V")
    pids = live_pids(instruments_set)
    assert pids
    stuck: list[int] = []
    left: list[int] = []
    bridge.leaveStuck.connect(lambda: stuck.append(1))
    bridge.left.connect(lambda: left.append(1))
    filemeter.set_flags(folder, fail=["set_voltage"])
    bridge.leave()
    until(lambda: stuck, what="stuck")
    assert instruments_set.shell.project == "g" and bridge.active and bridge.stuck
    assert [e["channel"] for e in bridge.notSafe] == ["m1:a"]
    assert "told to fail" in bridge.notSafe[0]["problem"]["words"]["en"]
    assert filemeter.last(folder)["a"] == 2.0
    assert not gone(pids, timeout=0.5)  # still connected: the workers are there
    assert bridge.instruments[0]["state"] == "connected"
    filemeter.set_flags(folder)  # the instrument can set again
    bridge.leave()  # Try again: a new zero, on the same instruments
    until(lambda: left, what="left")
    assert filemeter.last(folder)["a"] == 0.0
    assert len(stuck) == 1 and instruments_set.shell.project == ""
    assert gone(pids)


class _Engine:
    def deleteLater(self) -> None:
        pass


def test_entering_a_project_writes_no_instruments_file(
    instruments_set: Set, tmp_path: Path
) -> None:
    """The instruments hold no project file: opening a project writes the user's settings only."""
    instruments_set.context.live_factory = real_factory()
    bridge = instruments_set.instruments
    user = instruments_set.context.data_folder.user(
        instruments_set.users.create("u")
        if not instruments_set.shell.user
        else instruments_set.shell.user
    )
    assert instruments_set.shell.chooseUser(user.folder.name)
    before = {p for p in tmp_path.rglob("*") if p.is_file()}
    enter_project(instruments_set, "a")
    until(lambda: bridge.active, what="open")
    settle()
    fresh = {p for p in tmp_path.rglob("*") if p.is_file()} - before
    names = {p.name for p in fresh if not p.name.endswith(".log")}
    assert names <= {"settings.json"}, names  # the user's, not the instruments'


def test_a_zero_that_keeps_failing_then_leave_anyway_lets_the_instrument_go(
    instruments_set: Set, tmp_path: Path, worker_token: str
) -> None:
    bridge, folder = file_instruments(instruments_set, tmp_path)
    until(lambda: held(bridge, "m1:a").can_set, what="can set")
    assert refusal(bridge, "walks.set", "m1:a", "2") is None
    until(lambda: reading(bridge, "m1:a").value == 2.0, what="2 V")
    pids = live_pids(instruments_set)
    stuck: list[int] = []
    left: list[int] = []
    told: list[tuple] = []
    bridge.leaveStuck.connect(lambda: stuck.append(1))
    bridge.left.connect(lambda: left.append(1))
    bridge.refusedProblem.connect(
        lambda action, problem: told.append((action, problem))
    )
    filemeter.set_flags(folder, fail=["set_voltage"])
    bridge.leave()
    until(lambda: stuck, what="stuck")
    bridge.leaveAnyway()
    until(lambda: left, what="left")
    assert instruments_set.shell.project == "" and gone(pids)
    until(lambda: told, what="the message about the close")
    assert told[0][0] == "leave"
    assert "m1 · a" in told[0][1]["words"]["en"]
