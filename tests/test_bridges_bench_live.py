"""The bench bridge on the real live bench: the simulated source meter and the file source meter."""

import threading
import time
from pathlib import Path
from typing import Any

from nanoapp_core import bench
from nanoapp_core.settings import instruments_path

from tests.bridges_support import (
    Set,
    core_support,
    enter_project,
    real_factory,
    settle,
    until,
    gone,
)

pytest_plugins = ("tests.bridges_support",)

LIMITS = {"max_voltage": "10", "max_step": "0.5", "step_delay": "0.01"}


def role(bridge: Any, name: str) -> dict[str, Any]:
    (found,) = [r for r in bridge.roles if r["name"] == name]
    return found


def reading(bridge: Any, name: str, which: str = "voltage") -> dict[str, str]:
    (found,) = [r for r in role(bridge, name)["readings"] if r["name"] == which]
    return found


def simulated_bench(bridges: Set) -> Any:
    bridges.context.settings.simulated = True
    bridges.context.live_factory = real_factory()
    enter_project(bridges)
    bridge = bridges.bench
    until(lambda: bridge.active, what="the bench")
    return bridge


def live_pids(bridges: Set) -> list[int]:
    """The worker processes the live bench reports now (the real core's, on every system)."""
    return list(bridges.context.live_factory.live.pids())


def set_limits(bridge: Any, *names: str) -> None:
    for name in names:
        for limit, text in LIMITS.items():
            bridge.setLimit(name, limit, text)


def test_the_simulated_meter_from_nothing_to_a_walk_and_a_clean_leave(
    bench_set: Set, worker_token: str
) -> None:
    bridge = simulated_bench(bench_set)
    left: list[int] = []
    bridge.left.connect(lambda: left.append(1))
    assert bridge.todo["code"] == "add-instrument" and not bridge.ready
    assert any(d["driver"] == "sim-source-meter" for d in bridge.drivers)
    name = bridge.suggestName("sim-source-meter")
    assert name == "smu1"
    bridge.addInstrument(name, "sim-source-meter", "SIM::1")
    until(lambda: bridge.todo["code"] == "choose-channel", what="the next step")
    assert bridge.instruments[0]["simulated"] is True
    bridge.bind("gate", "smu1:a")
    bridge.bind("drain", "smu1:b")
    until(
        lambda: (
            bridge.instruments[0]["state"] == "connected"
            and bridge.todo == {"code": "set-limits", "name": "gate"}
        ),
        what="the connection",
    )
    assert not bridge.ready and {w["code"] for w in bridge.waiting} == {"no-limits"}
    # another plugin's role (the IV curve's smu) stays unbound and does not hold the next step
    only = {r["name"]: r["onlyFor"] for r in bridge.roles}
    assert only["smu"] == ["IV curve"] and only["gate"] == only["drain"] == []
    set_limits(bridge, "gate", "drain")
    until(lambda: bridge.ready, what="ready")
    assert bridge.todo["code"] == "experiments"
    assert role(bridge, "gate")["limits"][0] == {
        "name": "max_voltage",
        "unit": "V",
        "label": "",
        "text": "10",
        "error": "",
        "good": "10",
        "fromFile": False,
    }
    until(lambda: reading(bridge, "gate")["value"] != "–", what="a reading")
    assert reading(bridge, "gate")["unit"] == "V"
    assert reading(bridge, "gate", "current")["unit"].endswith("A")
    assert role(bridge, "gate")["readAt"] != ""
    bridge.setValue("gate", "2")
    until(lambda: reading(bridge, "gate")["value"] == "2.000", what="the walk to 2 V")
    until(lambda: not role(bridge, "gate")["walking"], what="the walk end")
    bridge.setValue("gate", "30")  # beyond the limit
    assert role(bridge, "gate")["setError"] == "beyond-limit"
    bridge.setValue("gate", "abc")
    assert role(bridge, "gate")["setError"] == "invalid"
    pids = live_pids(bench_set)
    assert pids  # a worker is running for the simulated meter
    bridge.leave()
    until(lambda: left, what="left")
    assert bench_set.shell.project == "" and not bridge.active
    assert gone(pids)


def file_bench(bridges: Set, tmp_path: Path) -> tuple[Any, Path]:
    support = core_support()
    folder = tmp_path / "m1"
    folder.mkdir()
    bench.save_instruments(
        instruments_path(bridges.context.folders.settings),
        {"m1": support.instrument(tmp_path, "m1")},
    )
    bridges.context.live_factory = real_factory()
    enter_project(bridges)
    bridge = bridges.bench
    until(lambda: bridge.active, what="the bench")
    bridge.bind("gate", "m1:a")
    until(lambda: bridge.instruments and bridge.instruments[0]["state"] == "connected")
    set_limits(bridge, "gate")
    bridge.setLimit("drain", "max_voltage", "10")  # a second role, left unbound
    return bridge, folder


def test_leaving_ends_with_the_channel_at_zero(
    bench_set: Set, tmp_path: Path, worker_token: str
) -> None:
    bridge, folder = file_bench(bench_set, tmp_path)
    until(lambda: role(bridge, "gate")["canSet"], what="can set")
    bridge.setValue("gate", "2")
    until(lambda: reading(bridge, "gate")["value"] == "2.000", what="2 V")
    left: list[int] = []
    bridge.left.connect(lambda: left.append(1))
    pids = live_pids(bench_set)
    assert pids
    bridge.leave()
    until(lambda: left, what="left")
    assert core_support().filemeter.last(folder)["a"] == 0.0
    assert gone(pids)


def test_quitting_with_a_channel_at_two_volts_returns_it_to_zero(
    bench_set: Set, tmp_path: Path, worker_token: str
) -> None:
    from nanoapp import app
    from nanoapp.bridges import Bridges, Experiments, Queue, Run, Runs

    bridge, folder = file_bench(bench_set, tmp_path)
    until(lambda: role(bridge, "gate")["canSet"], what="can set")
    bridge.setValue("gate", "2")
    until(lambda: reading(bridge, "gate")["value"] == "2.000", what="2 V")
    assert core_support().filemeter.last(folder)["a"] == 2.0
    runs = Runs(bench_set.context, bench_set.shell)
    experiments = Experiments(bench_set.context, bench_set.shell, bridge)
    run = Run(bench_set.context, bench_set.shell, bridge, experiments, runs)
    made = Bridges(
        bench_set.shell,
        bench_set.users,
        bench_set.projects,
        bench_set.settings,
        bench_set.language,
        bench_set.finder,
        bridge,
        runs,
        experiments,
        run,
        Queue(bench_set.context, bench_set.shell, bridge, experiments, run),
    )
    running = app.Running(None, _Engine(), made, None)
    pids = live_pids(bench_set)
    assert pids
    running.close()
    assert core_support().filemeter.last(folder)["a"] == 0.0
    assert gone(pids)


def test_a_first_zero_that_fails_keeps_the_bench_and_the_second_one_leaves(
    bench_set: Set, tmp_path: Path, worker_token: str
) -> None:
    """The real core: the driver cannot set the voltage; the bench stays open and connected
    (the workers live) until a second zero works; then it closes and the channel is at zero."""
    bridge, folder = file_bench(bench_set, tmp_path)
    support = core_support()
    until(lambda: role(bridge, "gate")["canSet"], what="can set")
    bridge.setValue("gate", "2")
    until(lambda: reading(bridge, "gate")["value"] == "2.000", what="2 V")
    pids = live_pids(bench_set)
    assert pids
    stuck: list[int] = []
    left: list[int] = []
    bridge.leaveStuck.connect(lambda: stuck.append(1))
    bridge.left.connect(lambda: left.append(1))
    support.filemeter.set_flags(folder, fail=["set_voltage"])
    bridge.leave()
    until(lambda: stuck, what="stuck")
    assert bench_set.shell.project == "g" and bridge.active and bridge.stuck
    assert [e["role"] for e in bridge.notSafe] == ["gate"]
    assert "told to fail" in bridge.notSafe[0]["reason"]
    assert support.filemeter.last(folder)["a"] == 2.0
    assert not gone(pids, timeout=0.5)  # still connected: the workers are there
    assert bridge.instruments[0]["state"] == "connected"
    support.filemeter.set_flags(folder)  # the instrument can set again
    bridge.leave()  # Try again: a new zero, on the same bench
    until(lambda: left, what="left")
    assert support.filemeter.last(folder)["a"] == 0.0
    assert len(stuck) == 1 and bench_set.shell.project == ""
    assert gone(pids)


def test_a_zero_that_keeps_failing_then_leave_anyway_lets_the_instrument_go(
    bench_set: Set, tmp_path: Path, worker_token: str
) -> None:
    bridge, folder = file_bench(bench_set, tmp_path)
    support = core_support()
    until(lambda: role(bridge, "gate")["canSet"], what="can set")
    bridge.setValue("gate", "2")
    until(lambda: reading(bridge, "gate")["value"] == "2.000", what="2 V")
    pids = live_pids(bench_set)
    stuck: list[int] = []
    left: list[int] = []
    told: list[tuple] = []
    bridge.leaveStuck.connect(lambda: stuck.append(1))
    bridge.left.connect(lambda: left.append(1))
    bridge.refused.connect(lambda *args: told.append(args))
    support.filemeter.set_flags(folder, fail=["set_voltage"])
    bridge.leave()
    until(lambda: stuck, what="stuck")
    bridge.leaveAnyway()
    until(lambda: left, what="left")
    assert bench_set.shell.project == "" and gone(pids)
    until(lambda: told, what="the message about the close")
    assert told[0][:2] == ("leave", "close-failed")
    assert "gate" in told[0][2]


class _Engine:
    def deleteLater(self) -> None:
        pass


def test_ten_projects_opened_and_left_leave_nothing_behind(
    bench_set: Set, tmp_path: Path, worker_token: str
) -> None:
    bridge, _ = file_bench(
        bench_set, tmp_path
    )  # the first project binds m1; the next are seeded
    before = threading.active_count()
    pids: list[int] = []
    for number in range(10):
        if number:
            enter_project(bench_set, f"g{number}")
            until(lambda: bridge.active and bridge.roles, what="open")
            until(
                lambda: (
                    bridge.instruments and bridge.instruments[0]["state"] == "connected"
                ),
                what="the seeded bench to connect",
            )
        pids += live_pids(bench_set)
        left: list[int] = []
        bridge.left.connect(lambda: left.append(1))
        bridge.leave()
        until(lambda: left, what="left")
        bridge.left.disconnect()
    assert len(pids) >= 10
    settle()
    assert gone(pids)
    until(lambda: threading.active_count() <= before, what="no thread left")


class _SlowOpen:
    """Makes a `LiveBench` whose open ends only when told, after its worker has started."""

    def __init__(self, gate: threading.Event) -> None:
        from nanoapp_core.live import LiveBench

        class Slow(LiveBench):
            seen: list[int] = []
            closed = threading.Event()

            def open(self) -> None:
                super().open()
                deadline = time.monotonic() + 20
                while not self.pids() and time.monotonic() < deadline:
                    time.sleep(0.02)
                Slow.seen = list(self.pids())
                gate.wait(30)

            def close(self, *args: Any, **kwargs: Any) -> Any:
                try:
                    return super().close(*args, **kwargs)
                finally:
                    Slow.closed.set()

        self.cls = Slow


def test_leaving_during_the_open_leaves_no_worker(
    bench_set: Set, tmp_path: Path, worker_token: str
) -> None:
    bridge, _ = file_bench(bench_set, tmp_path)
    left: list[int] = []
    bridge.left.connect(lambda: left.append(1))
    bridge.leave()
    until(lambda: left)
    gate = threading.Event()
    slow = _SlowOpen(gate).cls
    bench_set.context.live_factory.make = slow
    try:
        enter_project(
            bench_set, "g"
        )  # its bench binds m1: a worker starts while it opens
        until(lambda: slow.seen, what="the worker of the opening bench")
        assert bridge.opening
        bridge.leave()
        assert (
            bench_set.shell.project == "" and not bridge.opening
        )  # no wait for the open
        gate.set()
        assert slow.closed.wait(30)
        assert gone(slow.seen)
    finally:
        gate.set()


def test_entering_a_project_writes_only_the_seeded_bench(
    bench_set: Set, tmp_path: Path
) -> None:
    """With nothing to seed from nothing is written; with the bench of the user's last project, a copy of it."""
    bench_set.context.live_factory = real_factory()
    bridge = bench_set.bench
    user = bench_set.context.data_folder.user(
        bench_set.users.create("u")
        if not bench_set.shell.user
        else bench_set.shell.user
    )
    assert bench_set.shell.chooseUser(user.folder.name)
    before = {p for p in tmp_path.rglob("*") if p.is_file()}
    enter_project(bench_set, "a")
    until(lambda: bridge.active, what="open")
    settle()
    fresh = {p for p in tmp_path.rglob("*") if p.is_file()} - before
    names = {p.name for p in fresh if not p.name.endswith(".log")}
    assert names <= {"settings.json"}, names  # the user's, not the bench's
    assert bench_set.context.data_folder.bench_path(user, "a").exists() is False
    last = bench_set.context.data_folder.bench_path(user, "a")
    bench.save_project(
        last, bench.ProjectBench({"gate": bench.ProjectRole("m1:a", {})})
    )
    enter_project(bench_set, "b")
    until(lambda: bridge.opening is False and bridge.active, what="open again")
    child = bench_set.context.data_folder.bench_path(user, "b")
    until(lambda: child.exists(), what="the seeded bench")
    assert bench.load_project(child).roles["gate"].channel == "m1:a"


def test_the_cli_still_sees_what_the_bridge_saved(
    bench_set: Set, tmp_path: Path, worker_token: str
) -> None:
    bridge, _ = file_bench(bench_set, tmp_path)
    user = bench_set.context.data_folder.user(bench_set.shell.user)
    saved = bench.load_project(bench_set.context.data_folder.bench_path(user, "g"))
    assert saved.roles["gate"].limits == {
        "max_voltage": 10.0,
        "max_step": 0.5,
        "step_delay": 0.01,
    }
    left: list[int] = []
    bridge.left.connect(lambda: left.append(1))
    bridge.leave()
    until(lambda: left)
