"""The bench bridge, life: it opens with the project, closes on every way out, off the GUI thread."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core.settings import instruments_path

from nanoapp.bridges.bench import instruments as bench_bridge
from tests.bridges.test_bridges_bench_driver_states import instrument, role, show, shown
from tests.bridges.test_bridges_bench_actions import seen_problems
from tests.bridges_support import FakeFactory, Set, enter_project, settle, until
from tools.fakes.bench import blank_view

pytest_plugins = ("tests.bridges_support",)

REPO = Path(__file__).resolve().parent.parent.parent


def seen(signal: Any) -> list[tuple[Any, ...]]:
    """What `signal` emits from now on."""
    found: list[tuple[Any, ...]] = []
    signal.connect(lambda *args: found.append(args))
    return found


def gated(factory: FakeFactory, *, open: bool = False, close: bool = False):
    """Make every fake's `open` and/or `close` wait for the returned event."""
    gate = threading.Event()

    def setup(live: Any) -> None:
        if open:
            live.open_gate = gate
        if close:
            live.close_gate = gate

    factory.setup = setup
    return gate


def opened(bridges: Set, factory: FakeFactory, name: str = "g") -> Any:
    enter_project(bridges, name)
    until(lambda: bridges.bench.active, what="the bench to open")
    return factory.live


def test_nothing_opens_without_a_project(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    bench_set.shell.chooseUser(bench_set.users.create("u"))
    settle()
    assert fake_live.made == []
    bench = bench_set.bench
    assert not (bench.active or bench.opening or bench.closing or bench.ready)
    assert bench.instruments == [] and bench.roles == [] and bench.todo["code"] == ""


def test_entering_a_project_opens_a_bench_off_the_gui_thread(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    gate = gated(fake_live, open=True)
    bench = bench_set.bench
    flags = seen(bench.openingChanged)
    enter_project(bench_set)
    assert bench.opening and not bench.active
    until(lambda: fake_live.made and fake_live.live.opened.is_set(), what="open")
    assert fake_live.live.threads["open"] != threading.current_thread().name
    assert bench.opening and not bench.active  # still waiting for the gate
    gate.set()
    until(lambda: bench.active, what="active")
    assert not bench.opening
    assert len(flags) == 2
    kwargs = fake_live.live.kwargs
    context = bench_set.context
    user = context.data_folder.user(bench_set.shell.user)
    assert kwargs["instruments_path"] == instruments_path(context.folders.settings)
    assert kwargs["bench_path"] == context.data_folder.bench_path(user, "g")
    assert kwargs["simulated"] is False
    assert kwargs["plugins"] == []
    assert kwargs["seed"] == context.data_folder.bench_candidates(user, "g")
    assert callable(kwargs["on_change"])


def test_the_plugins_come_from_the_folders_of_the_settings(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    bench_set.context.app_root = REPO
    opened(bench_set, fake_live)
    names = {p.name for p in fake_live.live.kwargs["plugins"]}
    assert {"transfer-curve", "sim-source-meter"} <= names


def test_leaving_closes_off_the_gui_thread_then_leaves_the_project(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    gate = gated(fake_live, close=True)
    live = opened(bench_set, fake_live)
    bench, shell = bench_set.bench, bench_set.shell
    closing, left = seen(bench.closingChanged), seen(bench.left)
    bench.leave()
    assert bench.closing
    until(lambda: live.closing.is_set(), what="close")
    assert live.threads["close"] != threading.current_thread().name
    assert shell.project == "g" and not left  # not before the bench is closed
    gate.set()
    until(lambda: left, what="left")
    assert shell.project == "" and not bench.closing and not bench.active
    assert len(closing) == 2 and live.called("close") == [()]
    assert bench.notSafe == []


def test_a_second_leave_while_closing_is_ignored(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    gate = gated(fake_live, close=True)
    live = opened(bench_set, fake_live)
    bench = bench_set.bench
    left = seen(bench.left)
    bench.leave()
    bench.leave()
    gate.set()
    until(lambda: left, what="left")
    settle()
    assert len(left) == 1 and live.called("close") == [()]


def test_nothing_opens_on_a_closing_bench(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    gate = gated(fake_live, close=True)
    first = opened(bench_set, fake_live, "g")
    from tests.bridges_support import make_project

    other = make_project(bench_set, "h")
    bench_set.shell.chooseProject(other)
    until(lambda: first.closing.is_set(), what="close")
    settle()
    assert len(fake_live.made) == 1 and bench_set.bench.closing
    gate.set()
    until(lambda: len(fake_live.made) == 2, what="the next bench")


def test_a_bench_that_fails_to_open_says_so_and_is_not_retried(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    fake_live.setup = lambda live: setattr(live, "open_error", RuntimeError("boom"))
    bench = bench_set.bench
    refused = seen_problems(bench.refusedProblem)
    enter_project(bench_set)
    until(lambda: refused, what="refused")
    assert refused == [("open", "internal", {"detail": "boom"})]
    assert not bench.active and not bench.opening
    assert [(p["code"], p["facts"]) for p in bench.problems] == [
        ("open-failed", {"detail": "boom"})
    ]
    settle()
    assert len(fake_live.made) == 1
    assert fake_live.made[0].called("close") == [()]  # it was closed, not abandoned
    bench_set.shell.leaveProject()
    assert bench.problems == []


def test_the_setting_without_a_bench_opens_nothing(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    bench_set.settings.setShowSimulated(True)
    settle()
    assert fake_live.made == [] and bench_set.settings.showSimulated is True


def test_quitting_closes_the_bench_and_waits(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = opened(bench_set, fake_live)
    bench_set.bench.shutdown()
    assert live.closed.is_set() and live.called("close") == [()]
    bench_set.bench.shutdown()
    assert live.called("close") == [()]  # twice is safe


def test_quitting_while_the_bench_is_opening_closes_it_too(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    gate = gated(fake_live, open=True)
    enter_project(bench_set)
    until(lambda: fake_live.made and fake_live.live.opened.is_set())
    threading.Timer(0.2, gate.set).start()
    bench_set.bench.shutdown()
    assert fake_live.live.closed.is_set()


def test_late_callbacks_after_the_close_are_ignored(
    bench_set: Set, fake_live: FakeFactory
) -> None:
    live = opened(bench_set, fake_live)
    bench = bench_set.bench
    left = seen(bench.left)
    bench.leave()
    until(lambda: left)
    changes = seen(bench.rolesChanged) + seen(bench.instrumentsChanged)
    thread = threading.Thread(target=live.fire, args=("roles", "instruments"))
    thread.start()
    thread.join()
    settle()
    assert changes == []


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
