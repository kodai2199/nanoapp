"""A field still focused at a way out that did not leave it first (the window's close, a forced quit,
a key that leaves the project): what is typed is saved as on leaving the field, and a refused value
keeps the window and the project, its refusal shown."""

from __future__ import annotations

import signal
import sys

import pytest
from nanoapp_core.errors import Refused
from nanoapp_core.problems import Problem

from nanoapp.app import _on_signals

from tests.bridges_support import until
from tests.harness.instruments import InstrumentsScreen, Make, ready
from tests.harness.runs import record_of
from tests.runs_support import quick_run

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.runs",
    "tests.runs_support",
)

FIELDS = {"label": ("set_wired_to", "top gate"), "limit": ("set_channel_limit", "12")}
which_field = pytest.mark.parametrize("which", list(FIELDS))


def typed(make: Make, which: str, refused: bool = False) -> InstrumentsScreen:
    """The text typed in the field of smu1:a, the focus still in it."""
    screen = ready(make)
    method, text = FIELDS[which]
    if refused:
        screen.live.refuse[method] = Refused(Problem("invalid", {"reason": "not-text"}))
    box = screen.wired("smu1:a") if which == "label" else screen.limits("smu1:a")[0]
    screen.type_into(box, text)
    assert screen.live.called(method) == []
    return screen


def shown_refusal(screen: InstrumentsScreen, which: str) -> str:
    if which == "limit":
        return screen.limits("smu1:a")[0].property("errorText")
    banner = screen.handle("instrumentsMessage")
    return banner.property("text") if banner.shown() else ""


@which_field
def test_closing_the_window_saves_the_focused_field(instruments_screen, which) -> None:
    screen = typed(instruments_screen, which)
    window = screen.shown.window
    window.close()
    until(lambda: not window.isVisible(), what="the window gone")
    assert len(screen.live.called(FIELDS[which][0])) == 1


@which_field
def test_a_forced_quit_saves_the_focused_field(instruments_screen, which) -> None:
    screen = typed(instruments_screen, which)
    screen.shown.running.close()
    assert len(screen.live.called(FIELDS[which][0])) == 1


@which_field
def test_a_refused_value_keeps_the_window_open_once(instruments_screen, which) -> None:
    screen = typed(instruments_screen, which, refused=True)
    window = screen.shown.window
    assert window.close() is False
    screen.settle()
    assert window.isVisible() and not screen.instruments.closing
    assert screen.live.called("zero") == []
    assert shown_refusal(screen, which) != ""
    window.close()  # read, and closed again: nothing more is asked
    until(lambda: not window.isVisible(), what="the window gone")
    assert len(screen.live.called(FIELDS[which][0])) == 1


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS has its own close button")
def test_the_close_button_keeps_the_window_for_a_refused_limit(
    instruments_screen,
) -> None:
    screen = typed(instruments_screen, "limit", refused=True)
    screen.shown.click(screen.shown.find("windowClose"))
    screen.settle()
    assert screen.shown.window.isVisible() and shown_refusal(screen, "limit") != ""


WAYS = {
    "leave": lambda screen: screen.shown.bridges.navigator.leaveProject(False),
    "other user": lambda screen: screen.shown.bridges.shell.chooseUser(
        screen.shown.bridges.users.create("Bo")
    ),
}


@pytest.mark.parametrize("way", list(WAYS))
@which_field
def test_leaving_the_project_saves_the_focused_field(
    instruments_screen, which, way
) -> None:
    screen = typed(instruments_screen, which)
    WAYS[way](screen)
    until(lambda: screen.shown.bridges.shell.project == "", what="the project left")
    assert len(screen.live.called(FIELDS[which][0])) == 1


@pytest.mark.parametrize("way", list(WAYS))
@which_field
def test_a_refused_value_keeps_the_project(instruments_screen, which, way) -> None:
    screen = typed(instruments_screen, which, refused=True)
    WAYS[way](screen)
    screen.settle()
    assert screen.shown.bridges.shell.project != "" and not screen.instruments.closing
    assert shown_refusal(screen, which) != ""


def raising() -> bool:
    raise RuntimeError("the field broke")


@pytest.mark.parametrize("broken", [False, True], ids=["refused", "an error"])
def test_a_signal_closes_whatever_the_focused_field_answers(
    instruments_screen, broken
) -> None:
    screen = typed(instruments_screen, "limit", refused=True)
    window = screen.shown.window
    if broken:  # every time it is asked, the close after the zeroing too
        window.commitTyped = raising
    restore = _on_signals(screen.shown.running)
    try:
        signal.raise_signal(signal.SIGTERM)
        until(lambda: not window.isVisible(), what="the window gone")
    finally:
        restore()
    assert len(screen.live.called("zero")) == 1


def test_a_forced_quit_writes_the_notes_typed_in_the_focused_box(runs_screen) -> None:
    screen = runs_screen(lambda project: quick_run(project / "a", name="A"))
    screen.open_run("a")
    screen.settle()  # the page opened takes the focus first
    screen.focus_on(screen.handle("view.details.notesField.field"))
    screen.shown.type("typed, never left")
    assert record_of(screen.project / "a").get("notes", "") == ""
    screen.shown.running.close()
    assert record_of(screen.project / "a")["notes"] == "typed, never left"
