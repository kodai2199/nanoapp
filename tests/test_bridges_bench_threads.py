"""The GUI loop stays responsive (M5 F4): measured on the loop itself, never a fixed wait."""

import threading
from pathlib import Path
from typing import Any

from nanoapp_core import bench, environments

from tests.bridges_support import (
    FakeFactory,
    Set,
    core_support,
    enter_group,
    max_gap,
    real_factory,
    until,
)

pytest_plugins = ("tests.bridges_support",)

LIMIT = 0.1  # seconds: the longest gap between two ticks of the GUI loop


def release_later(gate: threading.Event, seconds: float) -> None:
    threading.Timer(seconds, gate.set).start()


def test_the_loop_ticks_while_open_blocks(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    gate = threading.Event()
    fake_live.setup = lambda live: setattr(live, "open_gate", gate)
    release_later(gate, 1.0)
    enter_group(bench_set)
    gap = max_gap(lambda: bench_set.bench.active)
    assert gap < LIMIT, gap


def test_the_loop_ticks_while_close_blocks(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    gate = threading.Event()
    fake_live.setup = lambda live: setattr(live, "close_gate", gate)
    enter_group(bench_set)
    until(lambda: bench_set.bench.active)
    left: list[int] = []
    bench_set.bench.left.connect(lambda: left.append(1))
    release_later(gate, 1.0)
    bench_set.bench.leave()
    gap = max_gap(lambda: left)
    assert gap < LIMIT, gap


def states(bridges: Set) -> dict[str, str]:
    return {i["name"]: i["state"] for i in bridges.bench.instruments}


def file_meters(bridges: Set, tmp_path: Path, **keys: Any) -> list[Path]:
    """Two file source meters in this PC's instruments file; returns their folders."""
    support = core_support()
    folders = []
    items = {}
    for name in ("m1", "m2"):
        (tmp_path / name).mkdir()
        folders.append(tmp_path / name)
        items[name] = support.instrument(
            tmp_path, name, **(keys if name == "m1" else {})
        )
    from nanoapp_core.settings import instruments_path

    bench.save_instruments(instruments_path(bridges.context.folders.settings), items)
    return folders


def test_the_loop_ticks_while_a_driver_never_answers_its_connect(
    bench_set: Set, tmp_path: Path, worker_token: str
) -> None:
    support = core_support()
    bench_set.context.live_factory = real_factory()
    folders = file_meters(bench_set, tmp_path, connect_timeout=60.0)
    support.filemeter.set_flags(folders[0], hang=["connect"])
    enter_group(bench_set)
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
    assert gap < LIMIT, gap
    bridge.disconnectInstrument("m1")  # ends the stuck connect
    bridge.zero()
    until(lambda: states(bench_set).get("m1") == "not connected", what="the end")
    left: list[int] = []
    bridge.left.connect(lambda: left.append(1))
    bridge.leave()
    gap = max_gap(lambda: left)
    assert gap < LIMIT, gap


def test_the_loop_ticks_while_an_environment_builds(
    bench_set: Set, tmp_path: Path, worker_token: str, monkeypatch: Any
) -> None:
    support = core_support()
    real = environments.ensure
    gate, started = threading.Event(), threading.Event()

    def slow(plugin: str, folder: Any, **kwargs: Any) -> Any:
        if plugin == "sim-source-meter":
            started.set()
            assert gate.wait(support.WAIT * 2)
        return real(plugin, folder, **kwargs)

    monkeypatch.setattr(
        environments, "is_ready", lambda plugin, folder: plugin != "sim-source-meter"
    )
    monkeypatch.setattr(environments, "ensure", slow)
    bench_set.context.settings.simulated = True
    bench_set.context.live_factory = real_factory()
    folders = file_meters(bench_set, tmp_path)
    from nanoapp_core.settings import instruments_path

    items = bench.load_instruments(instruments_path(bench_set.context.folders.settings))
    items["sim1"] = bench.Instrument("sim1", "sim-source-meter", "SIM::1", {}, {})
    bench.save_instruments(instruments_path(bench_set.context.folders.settings), items)
    enter_group(bench_set)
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
    assert gap < LIMIT, gap
    assert started.wait(support.WAIT)
    gate.set()
    until(lambda: states(bench_set).get("sim1") == "connected", what="sim1")
    del folders
    left: list[int] = []
    bridge.left.connect(lambda: left.append(1))
    bridge.leave()
    until(lambda: left, what="left")
