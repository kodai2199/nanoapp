from dataclasses import replace

"""The GUI loop stays responsive (M5 F4): measured on the loop itself, never a fixed wait."""

import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from core_support import filemeter, live as core_live

from nanoapp_core import bench, environments

from tests.bridges_support import (
    FakeFactory,
    Set,
    enter_project,
    max_gap,
    real_factory,
    until,
)

pytest_plugins = ("tests.bridges_support",)

LIMIT = 0.1  # seconds: how much longer than an idle loop's worst gap a gap may be
QUIET = 1.0  # seconds the idle loop is measured for, the baseline


def quiet_gap() -> float:
    """The longest gap of the loop while nothing blocks: what this machine does to it."""
    end = time.monotonic() + QUIET
    return max_gap(lambda: time.monotonic() >= end)


def check(gap: float, baseline: float) -> None:
    assert gap <= baseline + LIMIT, (gap, baseline)


def best_of_three(attempt: Callable[[int], tuple[float, float]]) -> None:
    """Pass when one of three attempts (gap while blocked, baseline) keeps the promise."""
    seen = []
    for number in range(3):
        gap, baseline = attempt(number)
        seen.append((gap, baseline))
        if gap <= baseline + LIMIT:
            return
    pytest.fail(f"the loop stalled in all three attempts (gap, baseline): {seen}")


def release_later(gate: threading.Event, seconds: float) -> None:
    threading.Timer(seconds, gate.set).start()


def test_the_loop_ticks_while_open_blocks(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    def attempt(number: int) -> tuple[float, float]:
        gate = threading.Event()
        fake_live.setup = lambda live: setattr(live, "open_gate", gate)
        baseline = quiet_gap()
        release_later(gate, 1.0)
        enter_project(bench_set, f"g{number}")
        gap = max_gap(lambda: bench_set.bench.active)
        left: list[int] = []
        bench_set.bench.left.connect(lambda: left.append(1))
        bench_set.bench.leave()
        until(lambda: left, what="left")
        return gap, baseline

    best_of_three(attempt)


def test_the_loop_ticks_while_close_blocks(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    def attempt(number: int) -> tuple[float, float]:
        gate = threading.Event()
        fake_live.setup = lambda live: setattr(live, "close_gate", gate)
        enter_project(bench_set, f"g{number}")
        until(lambda: bench_set.bench.active)
        left: list[int] = []
        bench_set.bench.left.connect(lambda: left.append(1))
        baseline = quiet_gap()
        release_later(gate, 1.0)
        bench_set.bench.leave()
        return max_gap(lambda: left), baseline

    best_of_three(attempt)


def states(bridges: Set) -> dict[str, str]:
    return {i["name"]: i["state"] for i in bridges.bench.instruments}


def file_meters(bridges: Set, tmp_path: Path, **keys: Any) -> list[Path]:
    """Two file source meters in this PC's instruments file; returns their folders."""
    folders = []
    items = {}
    for name in ("m1", "m2"):
        (tmp_path / name).mkdir()
        folders.append(tmp_path / name)
        items[name] = core_live.instrument(
            tmp_path, name, **(keys if name == "m1" else {})
        )
    from nanoapp_core.settings import instruments_path

    bench.save_instruments(instruments_path(bridges.context.folders.settings), items)
    return folders


def test_the_loop_ticks_while_a_driver_never_answers_its_connect(
    bench_set: Set, tmp_path: Path, worker_token: str
) -> None:
    bench_set.context.live_factory = real_factory()
    folders = file_meters(bench_set, tmp_path, connect_timeout=60.0)
    filemeter.set_flags(folders[0], hang=["connect"])
    baseline = quiet_gap()
    enter_project(bench_set)
    bridge = bench_set.bench
    until(lambda: bridge.active and len(bridge.instruments) == 2, what="the bench")
    bridge.bind("gate", "m1:a")
    bridge.bind("drain", "m2:a")
    gap = max_gap(
        lambda: (
            states(bench_set).get("m2") == "connected"
            and states(bench_set).get("m1") == "connecting"
        )
    )
    check(gap, baseline)
    bridge.disconnectInstrument("m1")  # ends the stuck connect
    bridge.zero()
    until(lambda: states(bench_set).get("m1") == "not connected", what="the end")
    left: list[int] = []
    bridge.left.connect(lambda: left.append(1))
    bridge.leave()
    gap = max_gap(lambda: left)
    check(gap, baseline)


def test_the_loop_ticks_while_an_environment_builds(
    bench_set: Set, tmp_path: Path, worker_token: str, monkeypatch: Any
) -> None:
    real = environments.ensure
    gate, started = threading.Event(), threading.Event()

    def slow(plugin: str, folder: Any, **kwargs: Any) -> Any:
        if plugin == "sim-source-meter":
            started.set()
            assert gate.wait(core_live.WAIT * 2)
        return real(plugin, folder, **kwargs)

    monkeypatch.setattr(
        environments, "is_ready", lambda plugin, folder: plugin != "sim-source-meter"
    )
    monkeypatch.setattr(environments, "ensure", slow)
    bench_set.context.settings = replace(bench_set.context.settings, simulated=True)
    bench_set.context.live_factory = real_factory()
    folders = file_meters(bench_set, tmp_path)
    from nanoapp_core.settings import instruments_path

    items = bench.load_instruments(instruments_path(bench_set.context.folders.settings))
    items["sim1"] = bench.Instrument("sim1", "sim-source-meter", "SIM::1", {}, {})
    bench.save_instruments(instruments_path(bench_set.context.folders.settings), items)
    baseline = quiet_gap()
    enter_project(bench_set)
    bridge = bench_set.bench
    until(lambda: bridge.active and len(bridge.instruments) == 3, what="the bench")
    bridge.bind("gate", "sim1:a")
    bridge.bind("drain", "m2:a")
    gap = max_gap(
        lambda: (
            states(bench_set).get("m2") == "connected"
            and states(bench_set).get("sim1") == "preparing"
        )
    )
    check(gap, baseline)
    assert started.wait(core_live.WAIT)
    gate.set()
    until(lambda: states(bench_set).get("sim1") == "connected", what="sim1")
    del folders
    left: list[int] = []
    bridge.left.connect(lambda: left.append(1))
    bridge.leave()
    until(lambda: left, what="left")
