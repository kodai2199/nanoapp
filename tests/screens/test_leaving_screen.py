"""Leaving a project, or closing the window, while a run goes or entries wait: the sheet the
window shows for each state of `Run.leaving` (M6 step 9, part E, pieces 1 to 3).

The fake control (`tools.fakes.run`) has no leaving states: the bridges drive it. A run
that never ends is the fake's `stop()` doing nothing; one that ends is `ends()`; a run that
cannot be abandoned is an `abandon` this file replaces on the control.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from tools.fakes import run as run_fake
from nanoapp_core.runcontrol import LeftBehind
from tests.bridges_support import until
from tests.harness.experiments import ExperimentsScreen, Make
from tests.harness.items import walk
from tests.screens.test_moving_around import mouse_back

pytest_plugins = ("tests.bridges_support", "tests.harness.experiments")

SHEET = "leavingSheet"
TITLE = "Transfer curve"


def going(make: Make, state: str) -> ExperimentsScreen:
    """The Experiments section of project `g` with the fake's state `state` told to the bridges."""
    screen = make(state=state)
    screen.seams.replay()
    run = screen.shown.bridges.run
    want = screen.seams.scene.view.state
    screen.shown.wait_until(lambda: run.view["state"] == want, f"the run to say {want}")
    screen.shown.wait_until(
        lambda: (
            screen.shown.bridges.queue.waiting == len(screen.seams.scene.queue.entries)
        ),
        "the queue",
    )
    screen.shown.settle()
    return screen


def ends(screen: ExperimentsScreen, state: str = "stopped") -> None:
    """The run ends as the core would tell it."""
    control = screen.seams.controls[-1]
    scene = run_fake.STATES[state]()
    control.scene = replace(control.scene, view=scene.view, offers=scene.offers)
    control.on_change()
    run = screen.shown.bridges.run
    until(lambda: not run.view["busy"], what="the run to end")
    screen.shown.settle()


def queue_now(screen: ExperimentsScreen, count: int) -> None:
    """The queue holds `count` entries."""
    queue = screen.seams.queues[-1]
    queue.scene = replace(
        queue.scene,
        queue=replace(
            queue.scene.queue,
            entries=run_fake.entries(*[0.1 * (i + 1) for i in range(count)]),
            waiting=count,
        ),
    )
    queue.on_change()
    screen.shown.wait_until(
        lambda: screen.shown.bridges.queue.waiting == count, f"{count} entries waiting"
    )
    screen.shown.settle()


def sheet(screen: ExperimentsScreen) -> Any:
    return screen.find(SHEET)


def shown_sheet(screen: ExperimentsScreen) -> Any:
    return screen.open_sheet(SHEET)


def says(screen: ExperimentsScreen, name: str) -> str:
    return str(screen.one(name).property("text"))


def present(screen: ExperimentsScreen, name: str) -> bool:
    return len(screen.items(name)) == 1


def closed(screen: ExperimentsScreen) -> bool:
    return not sheet(screen).property("visible")


def run_of(screen: ExperimentsScreen) -> Any:
    return screen.shown.bridges.run


def in_project(screen: ExperimentsScreen) -> bool:
    return screen.shown.bridges.shell.project == "g"


def at_the_projects(screen: ExperimentsScreen) -> bool:
    return screen.shown.bridges.shell.project == ""


# --- every way out --------------------------------------------------------------------------


def via_overview(screen: ExperimentsScreen, way: Callable[[], None]) -> None:
    """A way out of a section goes to the overview first, and the same again leaves."""
    shell = screen.shown.bridges.shell
    way()
    until(lambda: shell.section == "overview", what="the overview")
    way()


def way_escape(screen: ExperimentsScreen) -> None:
    via_overview(screen, lambda: screen.key(Qt.Key.Key_Escape))


def way_mouse_back(screen: ExperimentsScreen) -> None:
    """The back button of the mouse does what Esc does."""
    via_overview(screen, lambda: mouse_back(screen.shown))


def way_all_projects(screen: ExperimentsScreen) -> None:
    via_overview(screen, lambda: screen.shown.click(screen.find("backRow")))


def way_project(screen: ExperimentsScreen) -> None:
    bridges = screen.shown.bridges
    data_folder = screen.shown.context.data_folder
    data_folder.project_folder(data_folder.user(bridges.shell.user), "other")
    bridges.projects.refresh()
    screen.ctrl(Qt.Key.Key_F)
    screen.open_sheet("finder")
    screen.shown.type("other")
    screen.key(Qt.Key.Key_Return)


def way_user(screen: ExperimentsScreen) -> None:
    bridges = screen.shown.bridges
    screen.shown.context.data_folder.create_user("Second Person")
    bridges.users.refresh()
    screen.ctrl(Qt.Key.Key_F)
    screen.open_sheet("finder")
    screen.shown.type("Second Person")
    screen.key(Qt.Key.Key_Return)


def way_window(screen: ExperimentsScreen) -> None:
    assert screen.shown.window.close() is False  # held: the run is asked about first


WAYS: dict[str, Callable[[ExperimentsScreen], None]] = {
    "esc": way_escape,
    "mouse back": way_mouse_back,
    "all projects": way_all_projects,
    "project": way_project,
    "user": way_user,
    "window": way_window,
}
SCENES = ("running", "queue-idle", "queue")


@pytest.mark.parametrize("way", WAYS)
def test_every_way_out_asks_and_stay_keeps_the_project(
    experiments_screen: Make, way: str
) -> None:
    screen = going(experiments_screen, "queue")
    WAYS[way](screen)
    shown_sheet(screen)
    assert run_of(screen).leaving == "asking"
    assert screen.focus_name() == "leavingStay"
    assert in_project(screen)
    screen.key(Qt.Key.Key_Return)  # Stay has the focus
    until(lambda: closed(screen), what="the sheet to close")
    assert run_of(screen).leaving == ""
    assert in_project(screen)
    assert screen.shown.window.isVisible()
    assert screen.seams.controls[-1].calls.count(("stop",)) == 0
    until(lambda: screen.shown.focus_item() is not None, what="a focus")


@pytest.mark.parametrize("way", WAYS)
def test_every_way_out_with_nothing_going_goes_straight_on(
    experiments_screen: Make, way: str
) -> None:
    screen = going(experiments_screen, "form")
    if way == "window":
        screen.shown.window.close()
        until(lambda: not screen.shown.window.isVisible(), what="the window to close")
        return
    WAYS[way](screen)
    until(lambda: not in_project(screen), what="the project to go")
    assert run_of(screen).leaving == ""
    assert closed(screen)


# --- what it says ---------------------------------------------------------------------------


def test_a_run_going_asks_to_stop_it_and_leave(experiments_screen: Make) -> None:
    screen = going(experiments_screen, "running")
    way_escape(screen)
    shown_sheet(screen)
    assert TITLE in says(screen, "leavingRun")
    assert not present(screen, "leavingQueue")
    assert screen.one("leavingConfirm").property("text") == "Stop and leave"
    assert screen.one("leavingStay").property("text") == "Stay"
    assert not present(screen, "leavingState")
    assert not present(screen, "leavingForce")


def test_entries_waiting_ask_to_drop_them_and_say_leave(
    experiments_screen: Make,
) -> None:
    screen = going(experiments_screen, "queue-idle")
    way_escape(screen)
    shown_sheet(screen)
    assert not present(screen, "leavingRun")
    text = says(screen, "leavingQueue")
    assert "3" in text and "queue" in text
    assert screen.one("leavingConfirm").property("text") == "Leave"


def test_a_run_and_entries_say_both(experiments_screen: Make) -> None:
    screen = going(experiments_screen, "queue")
    way_escape(screen)
    shown_sheet(screen)
    assert TITLE in says(screen, "leavingRun")
    assert "3" in says(screen, "leavingQueue")
    assert screen.one("leavingConfirm").property("text") == "Stop and leave"


def test_the_question_follows_the_run_and_the_queue_while_it_is_open(
    experiments_screen: Make,
) -> None:
    screen = going(experiments_screen, "queue")
    way_escape(screen)
    shown_sheet(screen)
    queue_now(screen, 2)
    screen.shown.wait_until(
        lambda: "2" in says(screen, "leavingQueue"), "2 entries said"
    )
    ends(screen)
    screen.shown.wait_until(
        lambda: not present(screen, "leavingRun"), "the run line to go"
    )
    assert present(screen, "leavingQueue")
    screen.shown.wait_until(
        lambda: screen.one("leavingConfirm").property("text") == "Leave", "Leave"
    )
    assert run_of(screen).leaving == "asking"


def test_when_the_run_ends_and_nothing_waits_the_way_out_goes_on(
    experiments_screen: Make,
) -> None:
    screen = going(experiments_screen, "running")
    way_escape(screen)
    shown_sheet(screen)
    ends(screen)
    until(lambda: at_the_projects(screen), what="the project to go")
    until(lambda: closed(screen), what="the sheet to close")


# --- keys and clicks ------------------------------------------------------------------------


def test_esc_is_stay(experiments_screen: Make) -> None:
    screen = going(experiments_screen, "running")
    way_escape(screen)
    shown_sheet(screen)
    screen.key(Qt.Key.Key_Escape)
    until(lambda: closed(screen), what="the sheet to close")
    assert run_of(screen).leaving == ""
    assert in_project(screen)


def test_a_click_outside_does_not_dismiss_the_sheet(experiments_screen: Make) -> None:
    screen = going(experiments_screen, "running")
    way_escape(screen)
    shown_sheet(screen)
    screen.shown.window.grabWindow()
    QTest.mouseClick(
        screen.shown.window,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        QPoint(4, 4),
    )
    screen.shown.settle()
    assert sheet(screen).property("opened") is True
    assert run_of(screen).leaving == "asking"


def test_keys_behind_the_sheet_do_nothing(experiments_screen: Make) -> None:
    screen = going(experiments_screen, "running")
    way_escape(screen)
    shown_sheet(screen)
    for key in (Qt.Key.Key_Left, Qt.Key.Key_Down, Qt.Key.Key_F):
        screen.key(key)
    screen.key(Qt.Key.Key_2)
    assert sheet(screen).property("opened") is True
    assert run_of(screen).leaving == "asking"
    assert in_project(screen)


def test_the_stay_button_by_mouse_and_tab_reaches_both_buttons(
    experiments_screen: Make,
) -> None:
    screen = going(experiments_screen, "running")
    way_escape(screen)
    shown_sheet(screen)
    screen.key(Qt.Key.Key_Tab)
    assert screen.focus_name() == "leavingConfirm"
    screen.key(Qt.Key.Key_Tab)
    assert screen.focus_name() == "leavingStay"
    screen.shown.click(screen.one("leavingStay"))
    until(lambda: closed(screen), what="the sheet to close")
    assert run_of(screen).leaving == ""


def test_leave_with_only_entries_waiting_clears_them_and_goes(
    experiments_screen: Make,
) -> None:
    screen = going(experiments_screen, "queue-idle")
    way_escape(screen)
    shown_sheet(screen)
    screen.shown.click(screen.one("leavingConfirm"))
    until(lambda: at_the_projects(screen), what="the project to go")
    assert ("clear",) in screen.seams.queues[-1].calls
    until(lambda: closed(screen), what="the sheet to close")


def test_stop_and_leave_goes_to_stopping(experiments_screen: Make) -> None:
    screen = going(experiments_screen, "queue")
    way_escape(screen)
    shown_sheet(screen)
    screen.shown.click(screen.one("leavingConfirm"))
    until(lambda: run_of(screen).leaving == "stopping", what="stopping")
    assert ("stop",) in screen.seams.controls[-1].calls
    assert sheet(screen).property("opened") is True


# --- stopping (piece 2) ---------------------------------------------------------------------


def stopping(
    make: Make, state: str = "running"
) -> tuple[ExperimentsScreen, list[float]]:
    """The way out asked and confirmed on a run that does not end (the fake's `stop()` does
    nothing); the bridge's clock is a list of one number the test moves."""
    screen = going(make, state)
    clock = [1000.0]
    run_of(screen).clock = lambda: clock[0]
    way_escape(screen)
    shown_sheet(screen)
    screen.shown.click(screen.one("leavingConfirm"))
    until(lambda: run_of(screen).leaving == "stopping", what="stopping")
    screen.shown.settle()
    return screen, clock


def late(screen: ExperimentsScreen, clock: list[float]) -> None:
    """Ten seconds went by: the bridge offers "Leave anyway"."""
    clock[0] += 11.0
    run_of(screen)._leave.tick()
    until(lambda: run_of(screen).leaveCanForce, what="leaveCanForce")
    screen.shown.wait_until(lambda: present(screen, "leavingForce"), "Leave anyway")


def readings(screen: ExperimentsScreen) -> dict[str, str]:
    """What the bridges say each used role reads, as the sheet writes it."""
    bridges = screen.shown.bridges
    out: dict[str, str] = {}
    for role in bridges.run.usedRoles:
        entry = next(r for r in bridges.bench.roles if r["name"] == role)
        if entry["channel"] != "":
            out[role] = " · ".join(
                f"{r['value']} {r['unit']}"
                for r in entry["readings"]
                if r["value"] != "–"
            )
    return out


def test_stopping_says_it_with_the_runs_state_and_no_stay(
    experiments_screen: Make,
) -> None:
    screen, _ = stopping(experiments_screen, "stopping")
    assert sheet(screen).property("title") == "Stopping the run…"
    assert says(screen, "leavingState") == "Stopping"
    for name in (
        "leavingStay",
        "leavingConfirm",
        "leavingRun",
        "leavingQueue",
        "leavingForce",
    ):
        assert not present(screen, name), name
    assert sheet(screen).property("opened") is True


def test_the_state_in_words_follows_the_run(experiments_screen: Make) -> None:
    screen, _ = stopping(experiments_screen, "running")
    assert says(screen, "leavingState") == "Running"
    go_to = run_fake.STATES["making-safe"]()
    control = screen.seams.controls[-1]
    control.scene = replace(control.scene, view=go_to.view)
    control.on_change()
    screen.shown.wait_until(
        lambda: says(screen, "leavingState") == "Bringing instruments safe",
        "the new state",
    )


def test_stopping_shows_the_used_roles_and_their_readings(
    experiments_screen: Make,
) -> None:
    screen, _ = stopping(experiments_screen, "running")
    want = readings(screen)
    assert want
    assert len(screen.items("leavingRow")) == len(want)
    assert sorted(
        str(h.property("text")) for h in screen.items("leavingReading")
    ) == sorted(want.values())


def test_nothing_dismisses_the_stopping_sheet_and_nothing_acts_behind_it(
    experiments_screen: Make,
) -> None:
    screen, _ = stopping(experiments_screen)
    for key in (Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Space, Qt.Key.Key_Tab):
        screen.key(key)
    screen.shown.window.grabWindow()
    QTest.mouseClick(
        screen.shown.window,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        QPoint(4, 4),
    )
    screen.shown.settle()
    assert sheet(screen).property("opened") is True
    assert run_of(screen).leaving == "stopping"
    assert in_project(screen)
    assert screen.shown.window.close() is False
    assert run_of(screen).leaving == "stopping"


def test_leave_anyway_comes_after_the_wait_with_one_line_saying_what_it_does(
    experiments_screen: Make,
) -> None:
    screen, clock = stopping(experiments_screen)
    assert not present(screen, "leavingForce")
    assert not present(screen, "leavingForceNote")
    late(screen, clock)
    assert screen.one("leavingForce").property("text") == "Leave anyway"
    note = says(screen, "leavingForceNote")
    assert "program" in note and "instruments" in note
    assert run_of(screen).leaving == "stopping"


def test_leave_anyway_abandons_the_run_and_the_way_out_goes_on(
    experiments_screen: Make,
) -> None:
    screen, clock = stopping(experiments_screen)
    late(screen, clock)
    screen.shown.click(screen.one("leavingForce"))
    until(lambda: at_the_projects(screen), what="the project to go")
    assert [c[0] for c in screen.seams.controls[-1].calls].count("abandon") == 1
    until(lambda: closed(screen), what="the sheet to close")


def test_when_the_run_ends_the_sheet_goes_and_the_project_follows(
    experiments_screen: Make,
) -> None:
    screen, _ = stopping(experiments_screen, "queue")
    ends(screen)
    until(lambda: at_the_projects(screen), what="the project to go")
    until(lambda: closed(screen), what="the sheet to close")
    assert run_of(screen).leaving == ""
    assert ("clear",) in screen.seams.queues[-1].calls


def test_the_project_change_follows_a_run_that_ends_for_a_finder_choice(
    experiments_screen: Make,
) -> None:
    screen = going(experiments_screen, "running")
    way_project(screen)
    shown_sheet(screen)
    screen.shown.click(screen.one("leavingConfirm"))
    until(lambda: run_of(screen).leaving == "stopping", what="stopping")
    ends(screen)
    until(
        lambda: screen.shown.bridges.shell.project == "other", what="the other project"
    )


# --- stuck (piece 3) ------------------------------------------------------------------------

LEFT = LeftBehind(
    workers=(4242, 4243),
    instruments=("Keithley 2400",),
    not_safe=("The gate is still at 3.000 V",),
)


def wont_end(screen: ExperimentsScreen) -> list[tuple[Any, ...]]:
    """The control's first `abandon` fails; the forced one works and says what it left."""
    control = screen.seams.controls[-1]
    asked: list[tuple[Any, ...]] = []

    def abandon(reason: str = "", force: bool = False) -> bool:
        asked.append((reason, force))
        return force

    control.abandon = abandon
    control.left_behind = lambda: LEFT
    return asked


def stuck(make: Make) -> tuple[ExperimentsScreen, list[tuple[Any, ...]]]:
    screen, clock = stopping(make)
    asked = wont_end(screen)
    late(screen, clock)
    screen.shown.click(screen.one("leavingForce"))
    until(lambda: run_of(screen).leaving == "stuck", what="stuck")
    screen.shown.settle()
    return screen, asked


def test_a_run_that_would_not_end_says_why_and_offers_leave_anyway_again(
    experiments_screen: Make,
) -> None:
    screen, asked = stuck(experiments_screen)
    assert sheet(screen).property("opened") is True
    assert sheet(screen).property("title") == "The run would not end"
    assert says(screen, "leavingReason") == "The run's program would not end."
    assert screen.one("leavingForce").property("text") == "Leave anyway"
    assert not present(screen, "leavingStay")
    assert not present(screen, "leavingState")
    assert len(asked) == 1 and asked[0][1] is False
    assert screen.focus_name() != "leavingForce"  # the person Tabs to the danger button
    assert in_project(screen)


def test_stuck_starts_the_focus_on_the_sheet_and_enter_there_does_nothing(
    experiments_screen: Make,
) -> None:
    screen, asked = stuck(experiments_screen)
    assert screen.focus_name() != "leavingForce"
    assert sheet(screen).property("activeFocus") is True
    screen.key(Qt.Key.Key_Return)
    screen.key(Qt.Key.Key_Space)
    assert len(asked) == 1 and run_of(screen).leaving == "stuck"
    screen.key(Qt.Key.Key_Tab)
    assert screen.focus_name() == "leavingForce"
    screen.key(Qt.Key.Key_Return)
    until(lambda: len(asked) == 2, what="the forced abandon")


def test_leave_anyway_while_stopping_does_not_take_the_focus_when_it_appears(
    experiments_screen: Make,
) -> None:
    screen, clock = stopping(experiments_screen)
    late(screen, clock)
    assert present(screen, "leavingForce")
    assert screen.focus_name() != "leavingForce"
    screen.key(Qt.Key.Key_Return)
    screen.shown.settle()
    assert [c[0] for c in screen.seams.controls[-1].calls].count("abandon") == 0
    screen.key(Qt.Key.Key_Tab)
    assert screen.focus_name() == "leavingForce"


def test_nothing_dismisses_the_stuck_sheet(experiments_screen: Make) -> None:
    screen, _ = stuck(experiments_screen)
    screen.key(Qt.Key.Key_Escape)
    screen.shown.settle()
    assert sheet(screen).property("opened") is True
    assert run_of(screen).leaving == "stuck"


def test_the_second_leave_anyway_closes_the_project_and_says_what_was_left_behind(
    experiments_screen: Make,
) -> None:
    screen, asked = stuck(experiments_screen)
    screen.shown.click(screen.one("leavingForce"))
    until(lambda: at_the_projects(screen), what="the project to go")
    screen.shown.wait_until(lambda: present(screen, "leftRun"), "what was left")
    shown_sheet(screen)
    assert sheet(screen).property("title") == "The project was closed"
    assert TITLE in says(screen, "leftRun")
    assert "2" in says(screen, "leftWorkers")
    assert "Keithley 2400" in says(screen, "leftInstruments")
    assert [str(h.property("text")) for h in screen.items("leftNotSafe")] == list(
        LEFT.not_safe
    )
    assert not present(screen, "leavingForce")
    assert asked[-1][1] is True
    assert screen.focus_name() == "leavingClose"
    # A person's pointer reaches the button (hover) before the press: a synthetic press that comes
    # with no hover first can miss the button of a modal sheet that is already up (seen on Windows CI).
    screen.shown.hover(screen.one("leavingClose").item())
    screen.shown.click(screen.one("leavingClose"))
    until(lambda: closed(screen), what="the sheet to close")


def test_the_left_behind_sheet_closes_with_esc(experiments_screen: Make) -> None:
    screen, _ = stuck(experiments_screen)
    screen.shown.click(screen.one("leavingForce"))
    screen.shown.wait_until(lambda: present(screen, "leftRun"), "what was left")
    shown_sheet(screen)
    screen.key(Qt.Key.Key_Escape)
    until(lambda: closed(screen), what="the sheet to close")
    assert not present(screen, "leftRun")


# --- what the sheet says it will do (F3b item 5) ----------------------------------------------


@pytest.mark.parametrize("phase", ["stopping", "stuck"])
def test_stopping_and_stuck_list_the_roles_without_a_spinner(
    experiments_screen: Make, phase: str
) -> None:
    screen = (stopping if phase == "stopping" else stuck)(experiments_screen)[0]
    rows = screen.items("leavingRow")
    assert len(rows) == len(readings(screen))
    for row in rows:
        busy = [i for i in walk(row.item(), "a leaving row") if i.property("busy")]
        assert busy == [], "no spinner in the list of roles"


def test_leave_anyway_is_worded_as_what_will_happen_and_only_where_offered(
    experiments_screen: Make,
) -> None:
    screen, clock = stopping(experiments_screen)
    assert not present(screen, "leavingForceNote")
    late(screen, clock)
    note = says(screen, "leavingForceNote")
    assert note == (
        "Leave anyway ends the run's program; the instruments may be left as they are."
    )


def test_the_stuck_note_does_not_say_the_program_ends_again(
    experiments_screen: Make,
) -> None:
    screen, _ = stuck(experiments_screen)
    assert says(screen, "leavingReason") == "The run's program would not end."
    note = says(screen, "leavingForceNote")
    assert "ends the run's program" not in note
    assert "closes the project" in note and "instruments" in note


def test_the_queue_on_between_runs_is_said_to_be_switched_off(
    experiments_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    def scene() -> run_fake.Scene:
        base = run_fake.STATES["queue-idle"]()
        return replace(base, queue=replace(base.queue, on=True))

    monkeypatch.setitem(run_fake.STATES, "queue-idle-on", scene)
    screen = going(experiments_screen, "queue-idle-on")
    way_escape(screen)
    shown_sheet(screen)
    assert run_of(screen).leaveFacts["queueOn"] is True
    assert says(screen, "leavingQueueOn") == (
        "The queue is on; leaving switches it off."
    )


def test_the_queue_off_says_nothing_of_switching_it_off(
    experiments_screen: Make,
) -> None:
    screen = going(experiments_screen, "queue-idle")
    way_escape(screen)
    shown_sheet(screen)
    assert not present(screen, "leavingQueueOn")
