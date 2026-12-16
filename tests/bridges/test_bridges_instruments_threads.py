"""The GUI loop stays responsive (M5 F4): measured on the loop itself, never a fixed wait."""

from dataclasses import replace
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from core_support import filemeter, live as core_live

from nanoapp_core import instrument_files, environments

from tests.bridges.instruments_roles_support import bind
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
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    """Open and close each block for a second, one after the other."""

    def attempt(number: int) -> tuple[float, float]:
        opening, closing = threading.Event(), threading.Event()
        fake_live.setup = lambda live: (
            setattr(live, "open_gate", opening),
            setattr(live, "close_gate", closing),
        )
        baseline = quiet_gap()
        release_later(opening, 1.0)
        enter_project(instruments_set, f"g{number}")
        gap = max_gap(lambda: instruments_set.instruments.active)
        left: list[int] = []
        instruments_set.instruments.left.connect(lambda: left.append(1))
        release_later(closing, 1.0)
        instruments_set.instruments.leave()
        return max(gap, max_gap(lambda: left)), baseline

    best_of_three(attempt)


def states(bridges: Set) -> dict[str, str]:
    return {i["name"]: i["state"] for i in bridges.instruments.instruments}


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

    instrument_files.save_instruments(
        instruments_path(bridges.context.folders.settings), items
    )
    return folders


def test_the_loop_ticks_while_a_driver_never_answers_its_connect(
    instruments_set: Set, tmp_path: Path, worker_token: str
) -> None:
    instruments_set.context.live_factory = real_factory()
    folders = file_meters(instruments_set, tmp_path, connect_timeout=60.0)
    filemeter.set_flags(folders[0], hang=["connect"])
    baseline = quiet_gap()
    enter_project(instruments_set)
    bridge = instruments_set.instruments
    until(
        lambda: bridge.active and len(bridge.instruments) == 2, what="the instruments"
    )
    bind(bridge, "gate", "m1:a")
    bind(bridge, "drain", "m2:a")
    gap = max_gap(
        lambda: (
            states(instruments_set).get("m2") == "connected"
            and states(instruments_set).get("m1") == "connecting"
        )
    )
    check(gap, baseline)
    bridge.disconnectInstrument("m1")  # ends the stuck connect
    bridge.zero()
    until(lambda: states(instruments_set).get("m1") == "not connected", what="the end")
    left: list[int] = []
    bridge.left.connect(lambda: left.append(1))
    bridge.leave()
    gap = max_gap(lambda: left)
    check(gap, baseline)


def test_the_loop_ticks_while_an_environment_builds(
    instruments_set: Set, tmp_path: Path, worker_token: str, monkeypatch: Any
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
    instruments_set.context.settings = replace(
        instruments_set.context.settings, simulated=True
    )
    instruments_set.context.live_factory = real_factory()
    folders = file_meters(instruments_set, tmp_path)
    from nanoapp_core.settings import instruments_path

    items = instrument_files.load_instruments(
        instruments_path(instruments_set.context.folders.settings)
    )
    items["sim1"] = instrument_files.Instrument(
        "sim1", "sim-source-meter", "SIM::1", {}, {}
    )
    instrument_files.save_instruments(
        instruments_path(instruments_set.context.folders.settings), items
    )
    baseline = quiet_gap()
    enter_project(instruments_set)
    bridge = instruments_set.instruments
    until(
        lambda: bridge.active and len(bridge.instruments) == 3, what="the instruments"
    )
    bind(bridge, "gate", "sim1:a")
    bind(bridge, "drain", "m2:a")
    gap = max_gap(
        lambda: (
            states(instruments_set).get("m2") == "connected"
            and states(instruments_set).get("sim1") == "preparing"
        )
    )
    check(gap, baseline)
    assert started.wait(core_live.WAIT)
    gate.set()
    until(lambda: states(instruments_set).get("sim1") == "connected", what="sim1")
    del folders
    left: list[int] = []
    bridge.left.connect(lambda: left.append(1))
    bridge.leave()
    until(lambda: left, what="left")
