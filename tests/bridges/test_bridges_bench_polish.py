"""The bench bridge, polish: `reload` once however often it is pressed, and `since` on a monotonic clock."""

from __future__ import annotations

import threading
import time
from typing import Any

import pytest
from nanoapp.bridges.bench import instruments as bench_bridge
from tests.bridges_support import FakeFactory, Set, blank_view, settle, until
from tests.bridges.test_bridges_bench_final import instrument, role, show, shown

pytest_plugins = ("tests.bridges_support",)


# --- reload ---------------------------------------------------------------------------------


def test_reload_pressed_twice_in_a_row_reloads_once(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = shown(bench_set, fake_live, instruments=(instrument(),), roles=(role(),))
    assert len(fake_live.made) == 1
    bench_set.bench.reload()
    bench_set.bench.reload()
    until(lambda: len(fake_live.made) == 2 and bench_set.bench.active, what="a reload")
    settle(20)  # a third bench would be made by now: there must be none
    until(lambda: bench_set.bench.active, what="the bench")
    assert len(fake_live.made) == 2
    assert live.called("close") == [()]


def test_reload_while_an_open_is_running_is_ignored(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    shown(bench_set, fake_live, instruments=(instrument(),), roles=(role(),))
    gate = threading.Event()
    view = blank_view(ready=True, next="", waiting=())

    def prepare(live: Any) -> None:
        live.current = view
        live.open_gate = gate

    fake_live.setup = prepare
    bench_set.bench.reload()
    until(lambda: len(fake_live.made) == 2, what="the second bench")
    until(lambda: fake_live.live.opened.is_set(), what="its open to start")
    assert not bench_set.bench.active
    bench_set.bench.reload()  # the open is still running
    bench_set.bench.reload()
    gate.set()
    until(lambda: bench_set.bench.active, what="the bench")
    assert len(fake_live.made) == 2
    assert fake_live.live.called("close") == []


# --- the clock ----------------------------------------------------------------------------------


def test_since_and_now_are_on_the_monotonic_clock_not_the_wall_clock(
    bench_set: Set, fake_live: FakeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    mono = [500.0]
    wall = [1_700_000_000.0]
    monkeypatch.setattr(bench_bridge, "_monotonic", lambda: mono[0])
    monkeypatch.setattr(time, "time", lambda: wall[0])
    live = shown(bench_set, fake_live, instruments=(instrument(state="preparing"),))
    bench = bench_set.bench
    assert bench.instruments[0]["since"] == 500.0 and bench.now() == 500.0
    mono[0] = 530.0
    wall[0] -= 3600.0  # the wall clock is set back an hour: nothing may follow it
    assert bench.now() - bench.instruments[0]["since"] == 30.0
    mono[0] = 560.0
    wall[0] += 7200.0  # and forward two hours
    assert bench.now() - bench.instruments[0]["since"] == 60.0
    show(live, roles=(role(),))  # the same state seen again: `since` stays
    assert bench.instruments[0]["since"] == 500.0
    show(live, instruments=(instrument(state="connected"),))
    assert bench.instruments[0]["since"] == 560.0


def test_an_injected_clock_is_used_as_it_is(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    now = [100.0]
    bench_set.context.clock = lambda: now[0]
    live = shown(bench_set, fake_live, instruments=(instrument(state="preparing"),))
    bench = bench_set.bench
    assert bench.instruments[0]["since"] == 100.0
    now[0] = 90.0  # a clock that jumps back is the test's own doing
    assert bench.now() == 90.0
    show(live, instruments=(instrument(state="connected"),))
    assert bench.instruments[0]["since"] == 90.0
