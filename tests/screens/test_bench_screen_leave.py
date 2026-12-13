"""Leaving the bench: the zeroing sheet, a stuck close and every way out (M5 step 7, test 8)."""

from __future__ import annotations

import threading
from typing import Any

from PySide6.QtCore import Qt

from tools.fakes import bench as bench_fake
from tests.harness.bench import BenchScreen, Make
from tests.bridges_support import act, until
from tests.harness.items import walk
from nanoapp_core.problems import sentence
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support", "tests.harness.bench")


def gated(
    make: Make, view: Any = None, stuck: bool = False
) -> tuple[BenchScreen, threading.Event]:
    gate = threading.Event()

    def setup(live: Any) -> None:
        live.zero_gate = gate
        if stuck:
            live.zero_not_safe = bench_fake.stuck_notes()

    screen = make(view if view is not None else bench_fake.view(), setup=setup)
    until(lambda: screen.bench.active, what="the bench")
    screen.shown.settle()
    return screen, gate


def sheet(screen: BenchScreen) -> Any:
    return screen.handle("popups.zeroing")


def rows(screen: BenchScreen) -> list[str]:
    """The text of each channel the sheet lists."""
    return [
        text for r in screen.shown_in("popups.zeroing.zeroingRows") for text in _dots(r)
    ]


def _dots(handle: Any) -> list[str]:
    """The status text of every status dot below `handle`."""
    return [
        d.property("text")
        for d in walk(handle.item(), "the dots of a zeroing row")
        if d.property("status") is not None
    ]


def at_the_projects(screen: BenchScreen) -> bool:
    return screen.shown.bridges.shell.project == ""


def test_esc_shows_the_sheet_while_the_outputs_go_to_zero_and_nothing_dismisses_it(
    bench_screen: Make,
) -> None:
    screen, gate = gated(bench_screen)
    screen.to_overview()
    screen.key(Qt.Key.Key_Escape)
    until(lambda: screen.bench.closing, what="closing")
    screen.open_at("popups.zeroing")
    assert sheet(screen).property("title") == "Bringing outputs to zero…"
    assert sorted(rows(screen)) == ["drain", "gate"]
    for key in (Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Space, Qt.Key.Key_Tab):
        screen.key(key)
    assert sheet(screen).property("opened") is True
    assert screen.shown.bridges.shell.project != ""
    assert screen.handle("shell.statusLine").property("hints").toVariant() == []
    gate.set()
    until(lambda: at_the_projects(screen), what="the projects")
    until(lambda: not sheet(screen).property("visible"), what="the sheet closing")
    assert screen.live.closed.is_set()
    assert screen.live.calls.index(("zero",)) < screen.live.calls.index(("close",))
    until(lambda: screen.shown.focus_item() is not None, what="a focus")
    assert screen.shown.warnings == []


def test_alt_left_leaves_the_same_way(bench_screen: Make) -> None:
    screen, gate = gated(bench_screen)
    screen.to_overview()
    screen.key(Qt.Key.Key_Left, Qt.KeyboardModifier.AltModifier)
    screen.open_at("popups.zeroing")
    gate.set()
    until(lambda: at_the_projects(screen), what="the projects")


def test_the_all_projects_row_leaves_the_same_way(bench_screen: Make) -> None:
    screen, gate = gated(bench_screen)
    screen.to_overview()
    screen.shown.click(screen.handle("shell.nav.backRow"))
    screen.open_at("popups.zeroing")
    assert at_the_projects(screen) is False
    gate.set()
    until(lambda: at_the_projects(screen), what="the projects")


def test_the_finder_choosing_another_project_goes_through_the_same_path(
    bench_screen: Make,
) -> None:
    screen, gate = gated(bench_screen)
    bridges = screen.shown.bridges
    data_folder = screen.shown.context.data_folder
    user = data_folder.user(bridges.shell.user)
    made = data_folder.project_folder(user, "other")
    bridges.projects.refresh()
    screen.ctrl(Qt.Key.Key_F)
    screen.open_at("shell.finder")
    screen.shown.type("other")
    screen.key(Qt.Key.Key_Return)
    screen.open_at("popups.zeroing")
    assert bridges.shell.project != made.relative_to(user.folder).as_posix()  # not yet
    assert bridges.bench.closing
    gate.set()
    until(
        lambda: bridges.shell.project == made.relative_to(user.folder).as_posix(),
        what="the project",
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
    screen.open_at("popups.zeroing")
    gate.set()
    until(lambda: not window.isVisible(), what="the window closing")
    assert screen.live.closed.is_set()


# --- the zero leaves channels not safe: the bench stays open and connected -------------------------------


def stuck(screen: BenchScreen, gate: threading.Event) -> None:
    screen.to_overview()
    screen.key(Qt.Key.Key_Escape)
    until(lambda: screen.bench.closing, what="closing")
    gate.set()
    until(lambda: screen.bench.stuck and not screen.bench.closing, what="stuck")
    screen.open_at("popups.zeroing")
    until(
        lambda: (
            screen.shown.focus_item() == screen.handle("popups.zeroing.retryButton")
        ),
        what="Try again focused",
    )


def count(screen: BenchScreen, name: str) -> int:
    return len([c for c in screen.live.calls if c[0] == name])


def test_a_worker_that_ended_is_worded_in_the_language_on_the_leaving_sheet(
    bench_screen: Make,
) -> None:
    from nanoapp_core.live.views import NotSafe

    why = Problem(
        "died-waiting", {"name": "smu1", "method": "set", "exit_code": 3, "tail": ""}
    )
    screen, gate = gated(bench_screen)
    screen.live.zero_not_safe = (NotSafe("drain", "smu1:b", why),)
    stuck(screen, gate)
    entry = screen.bench.notSafe[0]
    assert entry["problem"]["code"] == "not-brought-to-zero"
    assert entry["problem"]["facts"]["reason"]["code"] == "died-waiting"
    wrapped = Problem("not-brought-to-zero", {"role": "drain", "reason": why.to_json()})
    assert entry["problem"]["words"]["en"] == sentence(wrapped)
    assert rows(screen) == [
        "drain could not be brought to zero: The plugin’s process (smu1) ended while it was asked “set” (exit code 3)."
    ]
    act(screen.shown.bridges.language, "setLanguage", code="it")
    until(
        lambda: (
            rows(screen)
            == [
                "Non è stato possibile portare drain a zero: Il processo del plugin (smu1) è terminato mentre gli si chiedeva “set” (codice di uscita 3)."
            ]
        ),
        what="Italian",
    )


def test_what_a_driver_said_on_the_leaving_sheet_is_labelled_the_plugin_s(
    bench_screen: Make,
) -> None:
    from nanoapp_core.live.views import NotSafe

    said = Problem("driver-said", {"detail": "relay stuck closed on channel a"})
    screen, gate = gated(bench_screen)
    screen.live.zero_not_safe = (NotSafe("drain", "smu1:b", said),)
    stuck(screen, gate)
    assert rows(screen) == [
        "drain could not be brought to zero: The plugin says: “relay stuck closed on channel a”"
    ]
    act(screen.shown.bridges.language, "setLanguage", code="it")
    until(
        lambda: (
            rows(screen)
            == [
                "Non è stato possibile portare drain a zero: Il plugin riporta: “relay stuck closed on channel a”"
            ]
        ),
        what="Italian",
    )


def test_a_stuck_zero_turns_the_sheet_red_lists_the_channels_and_offers_three_ways_on(
    bench_screen: Make,
) -> None:
    screen, gate = gated(bench_screen, stuck=True)
    stuck(screen, gate)
    assert sheet(screen).property("opened") is True
    assert sheet(screen).property("stuck") is True
    assert sheet(screen).property("title") == "Some outputs are not at zero"
    assert screen.shown.bridges.shell.project != ""  # nothing changed
    shown = rows(screen)
    assert shown == [
        "smu1 was lost with gate at 2.000 V: check the instrument",
        "drain could not be brought to zero: failed",
    ]
    assert [r["role"] for r in screen.bench.notSafe] == ["gate", "drain"]
    # Still open and connected: nothing was closed or released.
    assert screen.bench.active and count(screen, "close") == 0
    assert "still connected" in screen.handle(
        "popups.zeroing.stuckExplanation"
    ).property("text")
    assert screen.handle("popups.zeroing.retryButton").property("text") == "Try again"
    assert screen.handle("popups.zeroing.stayButton").property("text") == "Stay"
    assert (
        screen.handle("popups.zeroing.leaveButton").property("text") == "Leave anyway"
    )
    assert screen.handle("popups.zeroing.leaveButton").property("variant") == "danger"
    assert screen.shown.warnings == []


def test_try_again_zeroes_again_and_leaves_when_the_outputs_are_safe(
    bench_screen: Make,
) -> None:
    screen, gate = gated(bench_screen, stuck=True)
    stuck(screen, gate)
    assert count(screen, "zero") == 1
    screen.live.zero_not_safe = ()
    screen.key(Qt.Key.Key_Return)  # Try again has the focus
    until(lambda: at_the_projects(screen), what="the projects")
    assert count(screen, "zero") == 2 and count(screen, "close") == 1
    until(lambda: not sheet(screen).property("visible"), what="the sheet closing")


def test_try_again_that_fails_again_stays_stuck_and_the_bench_open(
    bench_screen: Make,
) -> None:
    screen, gate = gated(bench_screen, stuck=True)
    stuck(screen, gate)
    screen.key(Qt.Key.Key_Return)
    until(lambda: count(screen, "zero") == 2, what="a second zero")
    until(lambda: screen.bench.stuck and not screen.bench.closing, what="stuck again")
    assert sheet(screen).property("stuck") is True and not at_the_projects(screen)
    assert count(screen, "close") == 0 and screen.bench.active
    until(
        lambda: (
            screen.shown.focus_item() == screen.handle("popups.zeroing.retryButton")
        ),
        what="focus",
    )


def test_leave_anyway_closes_the_bench_and_leaves(bench_screen: Make) -> None:
    screen, gate = gated(bench_screen, stuck=True)
    stuck(screen, gate)
    screen.shown.click(screen.handle("popups.zeroing.leaveButton"))
    until(lambda: at_the_projects(screen), what="the projects")
    until(lambda: not sheet(screen).property("visible"), what="the sheet closing")
    assert count(screen, "close") == 1 and screen.live.closed.is_set()
    assert screen.shown.warnings == []


def test_stay_goes_back_to_the_same_open_bench_and_loses_nothing(
    bench_screen: Make,
) -> None:
    screen, gate = gated(bench_screen, stuck=True)
    stuck(screen, gate)
    screen.shown.click(screen.handle("popups.zeroing.stayButton"))
    until(lambda: not sheet(screen).property("visible"), what="the sheet closing")
    assert not at_the_projects(screen) and screen.bench.active
    assert not screen.bench.stuck and not screen.bench.opening
    assert len(screen.fake.made) == 1 and count(screen, "close") == 0
    assert [r["name"] for r in screen.bench.roles] == ["gate", "drain"]
    screen.to_bench()
    until(lambda: screen.shown.focus_item() is not None, what="a focus")
    # The channels are still not safe, and the bench says so where the user works.
    until(lambda: screen.handle("banners.notSafeMessage").shown(), what="the banner")
    # The user can leave again later, and it tries the zero again.
    screen.live.zero_not_safe = ()
    screen.to_overview()
    screen.key(Qt.Key.Key_Escape)
    until(lambda: at_the_projects(screen), what="the projects")
    assert count(screen, "zero") == 2 and count(screen, "close") == 1


def test_a_close_that_fails_after_a_clean_zero_leaves_and_says_so_on_the_next_screen(
    bench_screen: Make,
) -> None:
    screen, gate = gated(bench_screen)
    screen.live.not_safe = bench_fake.stuck_notes()
    gate.set()
    screen.to_overview()
    screen.key(Qt.Key.Key_Escape)
    until(lambda: at_the_projects(screen), what="the projects")
    until(screen.handle("shell.start.startMessage").shown, what="the message")
    text = screen.handle("shell.start.startMessage").property("text")
    assert "Check the instruments" in text and "gate smu1 · a" in text
    assert "drain smu1 · b" in text
    assert screen.shown.warnings == []


def test_a_sheet_closed_while_a_leave_waits_forgets_the_update_like_stay(
    bench_screen: Make, tmp_path: Any
) -> None:
    from pathlib import Path

    from PySide6.QtCore import QMetaObject

    screen, gate = gated(bench_screen, stuck=True)
    stuck(screen, gate)
    updates = screen.shown.bridges.updates
    folder = tmp_path / "update"
    folder.mkdir()
    updates._script, updates._made = Path("script.sh"), [folder]
    QMetaObject.invokeMethod(sheet(screen).item(), "close")
    until(lambda: updates._script is None, what="the update forgotten")
    assert not folder.exists()
