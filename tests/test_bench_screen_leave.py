"""Leaving the bench: the zeroing sheet, a stuck close and every way out (M5 step 7, test 8)."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt

from nanoapp import bench_fake
from tests.bench_screen_support import Screen
from tests.bridges_support import until

pytest_plugins = ("tests.bridges_support", "tests.bench_screen_support")

Make = Callable[..., Screen]


def gated(
    make: Make, view: Any = None, stuck: bool = False
) -> tuple[Screen, threading.Event]:
    gate = threading.Event()

    def setup(live: Any) -> None:
        live.close_gate = gate
        if stuck:
            live.not_safe = bench_fake.stuck_notes()

    screen = make(view if view is not None else bench_fake.view(), setup=setup)
    until(lambda: screen.bench.active, what="the bench")
    screen.shown.settle()
    return screen, gate


def sheet(screen: Screen) -> Any:
    return screen.shown.find("zeroingSheet")


def rows(screen: Screen) -> list[str]:
    """The text of each channel the sheet lists."""
    return [d.property("text") for r in screen.items("zeroingRow") for d in _dots(r)]


def _dots(item: Any) -> list[Any]:
    found = []
    stack = [item]
    while stack:
        current = stack.pop()
        if hasattr(current, "property") and current.property("status") is not None:
            found.append(current)
        if hasattr(current, "childItems"):
            stack.extend(current.childItems())
    return found


def at_the_groups(screen: Screen) -> bool:
    return screen.shown.bridges.shell.group == ""


def test_esc_shows_the_sheet_while_the_outputs_go_to_zero_and_nothing_dismisses_it(
    bench_screen: Make,
) -> None:
    screen, gate = gated(bench_screen)
    screen.key(Qt.Key.Key_Escape)
    until(lambda: screen.bench.closing, what="closing")
    screen.open_sheet("zeroingSheet")
    assert sheet(screen).property("title") == "Bringing outputs to zero…"
    assert sorted(rows(screen)) == ["drain", "gate"]
    for key in (Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Space, Qt.Key.Key_Tab):
        screen.key(key)
    assert sheet(screen).property("opened") is True
    assert screen.shown.bridges.shell.group != ""
    assert screen.prop("statusLine", "hints").toVariant() == []
    gate.set()
    until(lambda: at_the_groups(screen), what="the groups")
    until(lambda: not sheet(screen).property("visible"), what="the sheet closing")
    assert screen.live.closed.is_set()
    until(lambda: screen.shown.focus_item() is not None, what="a focus")
    assert screen.shown.warnings == []


def test_alt_left_leaves_the_same_way(bench_screen: Make) -> None:
    screen, gate = gated(bench_screen)
    screen.key(Qt.Key.Key_Left, Qt.KeyboardModifier.AltModifier)
    screen.open_sheet("zeroingSheet")
    gate.set()
    until(lambda: at_the_groups(screen), what="the groups")


def test_the_all_groups_row_leaves_the_same_way(bench_screen: Make) -> None:
    screen, gate = gated(bench_screen)
    screen.shown.click(screen.shown.find("backRow"))
    screen.open_sheet("zeroingSheet")
    assert at_the_groups(screen) is False
    gate.set()
    until(lambda: at_the_groups(screen), what="the groups")


def test_the_finder_choosing_another_group_goes_through_the_same_path(
    bench_screen: Make,
) -> None:
    screen, gate = gated(bench_screen)
    bridges = screen.shown.bridges
    workspace = screen.shown.context.workspace
    user = workspace.user(bridges.shell.user)
    made = workspace.group_folder(user, "other")
    bridges.groups.refresh()
    screen.ctrl(Qt.Key.Key_K)
    screen.open_sheet("finder")
    screen.shown.type("other")
    screen.key(Qt.Key.Key_Return)
    screen.open_sheet("zeroingSheet")
    assert bridges.shell.group != made.relative_to(user.folder).as_posix()  # not yet
    assert bridges.bench.closing
    gate.set()
    until(
        lambda: bridges.shell.group == made.relative_to(user.folder).as_posix(),
        what="the group",
    )
    until(
        lambda: screen.live is not None and bridges.bench.active, what="the new bench"
    )
    until(lambda: not sheet(screen).property("visible"), what="the sheet closing")


def test_a_window_close_request_shows_the_sheet_and_closes_after(
    bench_screen: Make,
) -> None:
    screen, gate = gated(bench_screen)
    window = screen.shown.window
    assert window.close() is False
    assert window.isVisible()
    screen.open_sheet("zeroingSheet")
    gate.set()
    until(lambda: not window.isVisible(), what="the window closing")
    assert screen.live.closed.is_set()


# --- a close that leaves channels not safe -------------------------------------------------------------


def stuck(screen: Screen, gate: threading.Event) -> None:
    screen.key(Qt.Key.Key_Escape)
    until(lambda: screen.bench.closing, what="closing")
    gate.set()
    until(lambda: not screen.bench.closing and screen.bench.notSafe != [], what="stuck")
    screen.open_sheet("zeroingSheet")
    until(
        lambda: screen.shown.focus_item() == screen.one("tryAgainButton"),
        what="Try again focused",
    )


def test_a_stuck_close_turns_the_sheet_red_lists_the_channels_and_offers_the_way_on(
    bench_screen: Make,
) -> None:
    screen, gate = gated(bench_screen, stuck=True)
    stuck(screen, gate)
    assert sheet(screen).property("opened") is True
    assert sheet(screen).property("stuck") is True
    assert sheet(screen).property("title") == "Some outputs are not at zero"
    assert screen.shown.bridges.shell.group != ""  # nothing changed
    shown = rows(screen)
    assert len(shown) == 2 and "gate" in shown[0] and "drain" in shown[1]
    assert [r["role"] for r in screen.bench.notSafe] == ["gate", "drain"]
    retry = screen.one("tryAgainButton")
    until(lambda: screen.shown.focus_item() == retry, what="Try again focused")
    assert screen.prop("leaveAnywayButton", "text") == "Leave anyway"
    assert screen.prop("stayButton", "text") == "Stay"


def test_try_again_closes_once_more_and_leaves_when_the_outputs_are_safe(
    bench_screen: Make,
) -> None:
    screen, gate = gated(bench_screen, stuck=True)
    stuck(screen, gate)
    closes = len([c for c in screen.live.calls if c[0] == "close"])
    screen.live.not_safe = ()
    screen.key(Qt.Key.Key_Return)  # Try again is focused
    until(lambda: at_the_groups(screen), what="the groups")
    assert len([c for c in screen.live.calls if c[0] == "close"]) == closes + 1
    until(lambda: not sheet(screen).property("visible"), what="the sheet closing")


def test_try_again_that_fails_again_stays_stuck(bench_screen: Make) -> None:
    screen, gate = gated(bench_screen, stuck=True)
    stuck(screen, gate)
    screen.key(Qt.Key.Key_Return)
    until(
        lambda: len([c for c in screen.live.calls if c[0] == "close"]) == 2,
        what="a second close",
    )
    until(
        lambda: not screen.bench.closing and screen.bench.notSafe != [],
        what="stuck again",
    )
    assert sheet(screen).property("stuck") is True
    assert at_the_groups(screen) is False
    until(
        lambda: screen.shown.focus_item() == screen.one("tryAgainButton"), what="focus"
    )


def test_leave_anyway_leaves_with_the_channels_not_safe(bench_screen: Make) -> None:
    screen, gate = gated(bench_screen, stuck=True)
    stuck(screen, gate)
    screen.shown.click(screen.one("leaveAnywayButton"))
    until(lambda: at_the_groups(screen), what="the groups")
    until(lambda: not sheet(screen).property("visible"), what="the sheet closing")
    assert screen.shown.warnings == []


def test_stay_drops_the_leave_and_opens_the_bench_again(bench_screen: Make) -> None:
    screen, gate = gated(bench_screen, stuck=True)
    stuck(screen, gate)
    screen.live.not_safe = ()
    screen.shown.click(screen.one("stayButton"))
    until(lambda: not sheet(screen).property("visible"), what="the sheet closing")
    assert at_the_groups(screen) is False
    until(lambda: screen.bench.active, what="the bench again")
    until(lambda: screen.shown.focus_item() is not None, what="a focus")
