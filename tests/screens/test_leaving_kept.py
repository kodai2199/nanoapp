"""Leaving the project, or closing the window, while the bench holds a channel a run left
(M6.4 D6, step 7c): the sheet asks, lists the kept channels and says leaving brings them to
zero (the core's close does); Stay keeps everything, Leave goes on. Fake state `leaving-kept`
(`tools.fakes.run`: the lock-in bench whose first source is kept on at 0.500 V)."""

from __future__ import annotations

import pytest
from nanoapp_core.live.views import KeptChannel
from PySide6.QtCore import Qt

from tests.bridges_support import until
from tests.experiments_screen_support import ExperimentsScreen, Make
from tests.screens.test_leaving_screen import (
    at_the_projects,
    closed,
    going,
    in_project,
    present,
    run_of,
    says,
    shown_sheet,
    way_escape,
    way_mouse_back,
    way_window,
)

pytest_plugins = ("tests.bridges_support", "tests.experiments_screen_support")


def kept_screen(make: Make) -> ExperimentsScreen:
    screen = going(make, "leaving-kept")
    live = (
        screen.fake.live
    )  # the fake bench remembers what its roles show kept (as StillLive)
    live.kept_channels = [
        KeptChannel(*role.channel.partition(":")[::2], *role.kept, "r1", role.name)
        for role in live.current.roles
        if role.kept is not None and role.channel
    ]
    live.fire("roles")
    until(lambda: len(screen.shown.bridges.bench.kept) == 1, what="the kept channel")
    return screen


def test_a_kept_channel_alone_asks_and_lists_it(experiments_screen: Make) -> None:
    screen = kept_screen(experiments_screen)
    way_escape(screen)
    shown_sheet(screen)
    assert not present(screen, "leavingRun") and not present(screen, "leavingQueue")
    assert "1 channel" in says(screen, "leavingKept")
    assert "zero" in says(screen, "leavingKept")
    assert says(screen, "leavingKeptRow") == "Sources 1 kept on at 0.500 V"
    assert screen.one("leavingConfirm").property("text") == "Leave"
    assert screen.one("leavingStay").property("text") == "Stay"
    assert screen.focus_name() == "leavingStay"


def test_the_question_names_each_kept_channel(experiments_screen: Make) -> None:
    screen = kept_screen(experiments_screen)
    run = run_of(screen)
    run.gate(lambda: None)
    until(lambda: run.leaving == "asking", what="the question")
    assert [row["role"] for row in run.leaveFacts["kept"]] == ["sources[0]"]
    assert run.leaveFacts["kept"][0]["value"] == "0.500"
    assert run.leaveFacts["kept"][0]["unit"] == "V"


@pytest.mark.parametrize("way", ["esc", "mouse back", "window"])
def test_every_way_out_asks_about_a_kept_channel_and_stay_keeps_it(
    experiments_screen: Make, way: str
) -> None:
    screen = kept_screen(experiments_screen)
    {"esc": way_escape, "mouse back": way_mouse_back, "window": way_window}[way](screen)
    shown_sheet(screen)
    assert run_of(screen).leaving == "asking"
    assert present(screen, "leavingKept")
    screen.key(Qt.Key.Key_Return)  # Stay has the focus: Enter is Stay
    until(lambda: closed(screen), what="the sheet to close")
    assert run_of(screen).leaving == ""
    assert in_project(screen) and screen.shown.window.isVisible()
    assert len(screen.shown.bridges.bench.kept) == 1  # Stay changed nothing


def test_escape_on_the_question_is_stay(experiments_screen: Make) -> None:
    screen = kept_screen(experiments_screen)
    way_escape(screen)
    shown_sheet(screen)
    screen.key(Qt.Key.Key_Escape)
    until(lambda: closed(screen), what="the sheet to close")
    assert in_project(screen) and run_of(screen).leaving == ""


def test_the_stay_button_by_mouse(experiments_screen: Make) -> None:
    screen = kept_screen(experiments_screen)
    way_escape(screen)
    shown_sheet(screen)
    screen.shown.click(screen.one("leavingStay"))
    until(lambda: closed(screen), what="the sheet to close")
    assert in_project(screen)


def test_leave_by_mouse_goes_on_through_the_bench(experiments_screen: Make) -> None:
    screen = kept_screen(experiments_screen)
    way_escape(screen)
    shown_sheet(screen)
    screen.shown.click(screen.one("leavingConfirm"))
    until(lambda: at_the_projects(screen), what="the project to go")
    until(lambda: closed(screen), what="the sheet to close")


def test_leave_by_keys_goes_on_through_the_bench(experiments_screen: Make) -> None:
    screen = kept_screen(experiments_screen)
    way_escape(screen)
    shown_sheet(screen)
    screen.key(Qt.Key.Key_Tab)
    assert screen.focus_name() == "leavingConfirm"
    screen.key(Qt.Key.Key_Return)
    until(lambda: at_the_projects(screen), what="the project to go")


def test_the_window_closes_after_leave(experiments_screen: Make) -> None:
    screen = kept_screen(experiments_screen)
    way_window(screen)
    shown_sheet(screen)
    screen.shown.click(screen.one("leavingConfirm"))
    until(lambda: not screen.shown.window.isVisible(), what="the window to close")


def test_without_a_kept_channel_the_window_closes_without_asking(
    experiments_screen: Make,
) -> None:
    screen = going(experiments_screen, "form")
    assert screen.shown.bridges.bench.kept == []
    screen.shown.window.close()
    until(lambda: not screen.shown.window.isVisible(), what="the window to close")
    assert run_of(screen).leaving == ""


def test_a_run_going_and_a_kept_channel_say_both(experiments_screen: Make) -> None:
    screen = going(experiments_screen, "running")
    live = screen.fake.live
    live.kept_channels = [KeptChannel("smu1", "b", 0.05, "V", "r0", "drain")]
    live.fire("roles")
    until(lambda: len(screen.shown.bridges.bench.kept) == 1, what="the kept channel")
    way_escape(screen)
    shown_sheet(screen)
    assert present(screen, "leavingRun") and present(screen, "leavingKept")
    assert (
        says(screen, "leavingKeptRow") == "drain kept on at 0.050 V"
    )  # a role of its own: its name
    assert screen.one("leavingConfirm").property("text") == "Stop and leave"
