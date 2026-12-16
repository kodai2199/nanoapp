"""The instruments bridge, life: it opens with the project, closes on every way out, off the GUI thread."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core.settings import instruments_path

from nanoapp.bridges.instruments import listing as instruments_bridge
from tests.bridges.test_bridges_instruments_driver_states import (
    instrument,
    role,
    show,
    shown,
)
from tests.bridges.test_bridges_instruments_actions import seen, seen_problems
from tests.bridges_support import FakeFactory, Set, enter_project, settle, until
from tools.fakes.instruments import blank_view

pytest_plugins = ("tests.bridges_support",)

REPO = Path(__file__).resolve().parent.parent.parent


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
    until(lambda: bridges.instruments.active, what="the instruments to open")
    return factory.live


def test_nothing_opens_without_a_project(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    instruments_set.shell.chooseUser(instruments_set.users.create("u"))
    settle()
    assert fake_live.made == []
    instruments = instruments_set.instruments
    assert not (
        instruments.active
        or instruments.opening
        or instruments.closing
        or instruments.ready
    )
    assert instruments.instruments == [] and instruments.todo["code"] == ""


def test_entering_a_project_opens_a_set_of_instruments_off_the_gui_thread(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    gate = gated(fake_live, open=True)
    instruments = instruments_set.instruments
    flags = seen(instruments.openingChanged)
    enter_project(instruments_set)
    assert instruments.opening and not instruments.active
    until(lambda: fake_live.made and fake_live.live.opened.is_set(), what="open")
    assert fake_live.live.threads["open"] != threading.current_thread().name
    assert instruments.opening and not instruments.active  # still waiting for the gate
    gate.set()
    until(lambda: instruments.active, what="active")
    assert not instruments.opening
    assert len(flags) == 2
    kwargs = fake_live.live.kwargs
    context = instruments_set.context
    assert kwargs["instruments_path"] == instruments_path(context.folders.settings)
    assert kwargs["simulated"] is False
    assert kwargs["plugins"] == []
    assert callable(kwargs["on_change"])


def test_the_plugins_come_from_the_folders_of_the_settings(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    instruments_set.context.app_root = REPO
    opened(instruments_set, fake_live)
    names = {p.name for p in fake_live.live.kwargs["plugins"]}
    assert {"fet-sweeps", "sim-source-meter"} <= names


def test_leaving_closes_off_the_gui_thread_then_leaves_the_project(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    gate = gated(fake_live, close=True)
    live = opened(instruments_set, fake_live)
    instruments, shell = instruments_set.instruments, instruments_set.shell
    closing, left = seen(instruments.closingChanged), seen(instruments.left)
    instruments.leave()
    assert instruments.closing
    until(lambda: live.closing.is_set(), what="close")
    assert live.threads["close"] != threading.current_thread().name
    assert shell.project == "g" and not left  # not before the instruments are closed
    gate.set()
    until(lambda: left, what="left")
    assert shell.project == "" and not instruments.closing and not instruments.active
    assert len(closing) == 2 and live.called("close") == [()]
    assert instruments.notSafe == []


def test_a_second_leave_while_closing_is_ignored(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    gate = gated(fake_live, close=True)
    live = opened(instruments_set, fake_live)
    instruments = instruments_set.instruments
    left = seen(instruments.left)
    instruments.leave()
    instruments.leave()
    gate.set()
    until(lambda: left, what="left")
    settle()
    assert len(left) == 1 and live.called("close") == [()]


def test_nothing_opens_on_a_closing_instruments(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    gate = gated(fake_live, close=True)
    first = opened(instruments_set, fake_live, "g")
    from tests.bridges_support import make_project

    other = make_project(instruments_set, "h")
    instruments_set.shell.chooseProject(other)
    until(lambda: first.closing.is_set(), what="close")
    settle()
    assert len(fake_live.made) == 1 and instruments_set.instruments.closing
    gate.set()
    until(lambda: len(fake_live.made) == 2, what="the next instruments")


def test_a_set_of_instruments_that_fails_to_open_says_so_and_is_not_retried(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    fake_live.setup = lambda live: setattr(live, "open_error", RuntimeError("boom"))
    instruments = instruments_set.instruments
    refused = seen_problems(instruments.refusedProblem)
    enter_project(instruments_set)
    until(lambda: refused, what="refused")
    assert refused == [("open", "internal", {"detail": "boom"})]
    assert not instruments.active and not instruments.opening
    assert [(p["code"], p["facts"]) for p in instruments.problems] == [
        ("open-failed", {"detail": "boom"})
    ]
    settle()
    assert len(fake_live.made) == 1
    assert fake_live.made[0].called("close") == [()]  # it was closed, not abandoned
    instruments_set.shell.leaveProject()
    assert instruments.problems == []


def test_the_setting_without_a_set_of_instruments_opens_nothing(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    instruments_set.settings.setShowSimulated(True)
    settle()
    assert fake_live.made == [] and instruments_set.settings.showSimulated is True


def test_quitting_closes_the_instruments_and_waits(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    live = opened(instruments_set, fake_live)
    instruments_set.instruments.shutdown()
    assert live.closed.is_set() and live.called("close") == [()]
    instruments_set.instruments.shutdown()
    assert live.called("close") == [()]  # twice is safe


def test_quitting_while_the_instruments_are_opening_closes_it_too(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    gate = gated(fake_live, open=True)
    enter_project(instruments_set)
    until(lambda: fake_live.made and fake_live.live.opened.is_set())
    threading.Timer(0.2, gate.set).start()
    instruments_set.instruments.shutdown()
    assert fake_live.live.closed.is_set()


def test_reload_while_an_open_is_running_is_ignored(
    instruments_set: Set, fake_live: FakeFactory
) -> None:
    shown(instruments_set, fake_live, instruments=(instrument(),), roles=(role(),))
    gate = threading.Event()
    view = blank_view(ready=True, next="", waiting=())

    def prepare(live: Any) -> None:
        live.current = view
        live.open_gate = gate

    fake_live.setup = prepare
    instruments_set.instruments.reload()
    until(lambda: len(fake_live.made) == 2, what="the second instruments")
    until(lambda: fake_live.live.opened.is_set(), what="its open to start")
    assert not instruments_set.instruments.active
    instruments_set.instruments.reload()  # the open is still running
    instruments_set.instruments.reload()
    gate.set()
    until(lambda: instruments_set.instruments.active, what="the instruments")
    assert len(fake_live.made) == 2
    assert fake_live.live.called("close") == []


# --- the clock ----------------------------------------------------------------------------------


def test_since_and_now_are_on_the_monotonic_clock_not_the_wall_clock(
    instruments_set: Set, fake_live: FakeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    mono = [500.0]
    wall = [1_700_000_000.0]
    monkeypatch.setattr(instruments_bridge, "_monotonic", lambda: mono[0])
    monkeypatch.setattr(time, "time", lambda: wall[0])
    live = shown(
        instruments_set, fake_live, instruments=(instrument(state="preparing"),)
    )
    instruments = instruments_set.instruments
    assert instruments.instruments[0]["since"] == 500.0 and instruments.now() == 500.0
    mono[0] = 530.0
    wall[0] -= 3600.0  # the wall clock is set back an hour: nothing may follow it
    assert instruments.now() - instruments.instruments[0]["since"] == 30.0
    mono[0] = 560.0
    wall[0] += 7200.0  # and forward two hours
    assert instruments.now() - instruments.instruments[0]["since"] == 60.0
    show(live, roles=(role(),))  # the same state seen again: `since` stays
    assert instruments.instruments[0]["since"] == 500.0
    show(live, instruments=(instrument(state="connected"),))
    assert instruments.instruments[0]["since"] == 560.0
