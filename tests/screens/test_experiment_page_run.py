"""The page of an experiment while a run goes (M6 step 9, part C, first half): the form locked and the
state in words, Pause / Resume / Stop and their keys, the progress, the live plot and log, the instruments
card, focus through every state change and geometry. Italian is not asserted (part F). The states are the
fake's (`tools.fakes.run`): `starting running running-noprogress paused stopping making-safe`."""

from __future__ import annotations

from dataclasses import replace

import pytest
from nanoapp_core.live.views import ReadingView
from PySide6.QtCore import Qt

from tools.fakes import bench as bench_fake
from tools.fakes import run as run_fake
from tests.harness.screen import accessible
from tests.bridges_support import until
from tests.harness.page import FORM, go, open_page, open_run, PageScreen
from tests.harness.experiments import Make
from tests.harness.screen import ctrl_cap
from tests.screens.test_experiment_page import inside_window

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)

NOTES = "details.notesField.field"
WORDS = {
    "starting": "Starting",
    "running": "Running",
    "paused": "Paused",
    "stopping": "Stopping",
    "making-safe": "Bringing instruments safe",
}


def type_in(page: PageScreen, path: str, text: str) -> None:
    page.screen.focus_on(page.visible(path))
    page.screen.shown.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    page.screen.shown.type(text)


# 1. the locked form and the state in words


@pytest.mark.parametrize("state", list(WORDS))
def test_the_tag_says_the_state_in_words(experiments_screen: Make, state: str) -> None:
    page = open_run(experiments_screen, state)
    assert page.says("header.stateTag") == WORDS[state]
    assert page.run.locked


def test_the_tag_follows_the_state_through_a_run(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    for state in ("paused", "running", "stopping", "making-safe"):
        go(page, state)
        assert page.says("header.stateTag") == WORDS[state], state


def test_the_parameters_and_name_and_sample_are_locked_and_the_card_says_so(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    inputs = page.inputs()
    assert len(inputs) >= 5
    assert not any(h.property("enabled") for h in inputs)
    assert not page.visible("details.nameField.field").property("enabled")
    assert not page.visible("details.sampleField.field").property("enabled")
    assert page.texts_at("paramsCard.parametersCorner") == ["Locked while measuring"]
    assert (
        page.present("paramsCard.defaultsButton") == []
    )  # nothing to put back in a run


def test_nothing_typed_in_a_locked_field_reaches_the_bridge(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    before = (dict(page.run.values), page.run.name, page.run.sample)
    screen.focus_on(page.inputs()[0])
    screen.shown.type("9")
    screen.shown.settle()
    assert (dict(page.run.values), page.run.name, page.run.sample) == before


def test_the_notes_stay_editable_and_reach_the_bridge(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    notes = page.visible("details.notesField.field")
    assert notes.property("enabled") and not notes.property("readOnly")
    type_in(page, NOTES, "warm start")
    assert ("set_notes", "warm start") not in page.calls  # kept when the field is left
    screen.shown.key(Qt.Key.Key_Tab)
    until(lambda: ("set_notes", "warm start") in page.calls, what="the notes")
    assert page.texts_at("details.fieldsCorner") == ["Notes stay editable"]


def test_pause_is_a_plain_button_stop_the_strong_one_and_notes_look_live(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    pause, stop = page.visible("header.pauseButton"), page.visible("header.stopButton")
    assert pause.property("variant") == "plain" and not pause.property("large")
    assert stop.property("variant") == "danger" and stop.property("large")
    assert page.texts_at("header.stopHint") == ["Stop: outputs go to zero"]
    assert page.visible("details.notesField").property("lively") is True
    assert page.visible("details.nameField").property("lively") is None
    go(page, "stopped")
    assert page.present("header.stopHint") == []
    assert page.visible("details.notesField").property("lively") is False


def test_the_form_unlocks_when_the_run_is_over_and_the_card_goes_quiet(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    go(page, "stopped")
    assert not page.run.locked
    assert all(h.property("enabled") for h in page.inputs())
    assert page.present("paramsCard.parametersCorner") == []
    assert page.texts_at("details.fieldsCorner") == []
    assert page.says("header.stateTag") != "Running"


# 2. the header's actions and their keys

CAN_PAUSE = {
    "starting": False,
    "running": True,
    "paused": True,
    "stopping": False,
    "making-safe": False,
}


def calls(page: PageScreen, name: str) -> int:
    return len([c for c in page.calls if c[0] == name])


def on_plot(page: PageScreen) -> None:
    page.screen.focus_on(page.visible("plotCard.runPlot"))


@pytest.mark.parametrize("state", list(WORDS))
def test_start_is_replaced_by_pause_and_stop_and_stop_works_in_every_state(
    experiments_screen: Make, state: str
) -> None:
    page = open_run(experiments_screen, state)
    assert page.present("header.startButton") == []
    assert page.present("header.startLine") == []
    pause = page.visible("header.pauseButton")
    assert pause.property("text") == ("Resume" if state == "paused" else "Pause")
    assert bool(pause.property("enabled")) is CAN_PAUSE[state]
    assert page.visible("header.stopButton").property("text") == "Stop"
    assert page.visible("header.stopButton").property("enabled")
    assert "Space" in accessible(pause, "Description")
    assert ctrl_cap(".") in accessible(page.visible("header.stopButton"), "Description")


def test_the_buttons_reach_pause_resume_and_stop(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    screen.click(page.visible("header.pauseButton"))
    until(lambda: calls(page, "pause") == 1, what="pause")
    go(page, "paused")
    assert page.visible("header.pauseButton").property("text") == "Resume"
    screen.click(page.visible("header.pauseButton"))
    until(lambda: calls(page, "resume") == 1, what="resume")
    screen.click(page.visible("header.stopButton"))
    until(lambda: calls(page, "stop") == 1, what="stop")
    assert calls(page, "pause") == 1 and calls(page, "resume") == 1


def test_space_pauses_and_resumes_when_no_text_field_has_the_focus(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    on_plot(page)
    page.screen.shown.key(Qt.Key.Key_Space)
    until(lambda: calls(page, "pause") == 1, what="pause")
    go(page, "paused")
    on_plot(page)
    page.screen.shown.key(Qt.Key.Key_Space)
    until(lambda: calls(page, "resume") == 1, what="resume")
    assert calls(page, "pause") == 1


def test_a_space_typed_in_the_notes_does_not_pause(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    type_in(page, NOTES, "a")
    screen.shown.key(Qt.Key.Key_Space)
    screen.shown.type("b")
    screen.shown.settle()
    assert page.visible("details.notesField.field").property("text") == "a b"
    assert calls(page, "pause") == 0 and calls(page, "resume") == 0


@pytest.mark.parametrize("state", list(WORDS))
def test_ctrl_full_stop_stops_in_every_state_before_the_ending(
    experiments_screen: Make, state: str
) -> None:
    page = open_run(experiments_screen, state)
    on_plot(page)
    page.screen.shown.key(Qt.Key.Key_Period, Qt.KeyboardModifier.ControlModifier)
    until(lambda: calls(page, "stop") == 1, what="stop")


def test_ctrl_full_stop_works_from_the_notes_too(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    type_in(page, NOTES, "x")
    page.screen.shown.key(Qt.Key.Key_Period, Qt.KeyboardModifier.ControlModifier)
    until(lambda: calls(page, "stop") == 1, what="stop")
    assert page.visible("details.notesField.field").property("text") == "x"


@pytest.mark.parametrize("state", ["starting", "stopping", "making-safe"])
def test_space_does_nothing_where_a_run_cannot_be_paused(
    experiments_screen: Make, state: str
) -> None:
    page = open_run(experiments_screen, state)
    on_plot(page)
    page.screen.shown.key(Qt.Key.Key_Space)
    page.screen.shown.settle()
    assert calls(page, "pause") == 0 and calls(page, "resume") == 0


def test_neither_key_does_anything_before_a_run(experiments_screen: Make) -> None:
    screen = experiments_screen((FORM,), real_open=True)
    page = open_page(screen, FORM.ref)
    on_plot(page)
    screen.shown.key(Qt.Key.Key_Space)
    screen.shown.key(Qt.Key.Key_Period, Qt.KeyboardModifier.ControlModifier)
    screen.shown.settle()
    assert [c[0] for c in page.calls if c[0] in ("pause", "resume", "stop")] == []
    assert page.visible("header.startButton").property("text") == "Start"
    assert (
        page.present("header.pauseButton") == []
        and page.present("header.stopButton") == []
    )


# 3. the progress above the plot


def progress(page: PageScreen) -> tuple[str, str, str]:
    bar = page.visible("plotCard.runProgress")
    return (
        str(bar.property("leftText")),
        str(bar.property("middleText")),
        str(bar.property("rightText")),
    )


def test_the_progress_says_points_elapsed_and_time_left_with_a_bar(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    assert progress(page) == ("47 of 81 points", "00:38 elapsed", "about 00:26 left")
    bar = page.visible("plotCard.runProgress")
    assert bar.property("value") == pytest.approx(47 / 81)
    assert bar.property("barShown")
    top = bar.item().mapToItem(page.screen.root(), 0, 0).y()
    plot = (
        page.visible("plotCard.runPlot").item().mapToItem(page.screen.root(), 0, 0).y()
    )
    assert top < plot  # above the plot


def test_the_elapsed_time_and_the_estimate_follow_the_clock_as_it_ticks(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    page.clock[0] += 5
    page.run._watch.tick()
    until(lambda: progress(page)[1] == "00:43 elapsed", what="the tick")
    assert progress(page)[2] == "about 00:21 left"
    page.clock[0] += 125
    page.run._watch.tick()
    until(lambda: progress(page)[1] == "02:48 elapsed", what="the next tick")
    assert (
        progress(page)[2] == "about 00:00 left"
    )  # past the estimate: nothing negative


def test_without_a_total_there_is_no_bar_and_no_estimate(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running-noprogress")
    assert progress(page) == ("47 points", "00:38 elapsed", "")
    bar = page.visible("plotCard.runProgress")
    assert not bar.property("barShown")
    assert page.present("plotCard.runProgress.track") == []
    page.clock[0] += 3
    page.run._watch.tick()
    until(lambda: progress(page)[1] == "00:41 elapsed", what="the tick")
    assert progress(page)[2] == ""


def test_a_run_that_starts_says_nothing_it_does_not_know(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "starting")
    assert progress(page) == ("0 points", "00:00 elapsed", "")
    assert not page.visible("plotCard.runProgress").property("barShown")


@pytest.mark.parametrize("state", ["paused", "stopping", "making-safe"])
def test_the_progress_stays_while_a_run_is_paused_or_ending(
    experiments_screen: Make, state: str
) -> None:
    page = open_run(experiments_screen, state)
    assert progress(page)[0] == "47 of 81 points"
    assert page.visible("plotCard.runProgress").property("barShown")


def test_there_is_no_progress_before_a_run(experiments_screen: Make) -> None:
    screen = experiments_screen((FORM,), real_open=True)
    page = open_page(screen, FORM.ref)
    assert page.present("plotCard.runProgress") == []


# 4. the live plot and the log card


def plot_count(page: PageScreen) -> int:
    return int(page.visible("plotCard.runPlot").property("count"))


def arrive(page: PageScreen, upto: int) -> None:
    """The core tells the points `upto` of the sweep, as it would (from the test's thread, which is the
    GUI's: the bridge queues them)."""
    control = page.screen.seams.controls[-1]
    rows = list(run_fake.curve(upto))[len(control.scene.points) :]
    control.scene = replace(
        control.scene, points=tuple(control.scene.points) + tuple(rows)
    )
    control.on_points(run_fake.RUN, rows)


def say(page: PageScreen, text: str, level: str = "info") -> None:
    control = page.screen.seams.controls[-1]
    control.on_log(run_fake.RUN, run_fake.line(40, text, level))


def test_the_plot_card_is_live_with_the_points_the_run_has(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    assert not page.visible("plotCard").property("idle")
    assert (
        page.present("plotCard.idleLine") == []
        and page.present("plotCard.idleTitle") == []
    )
    assert [p["feed"].count for p in page.run.plots] == [47, 47]
    assert plot_count(page) == 47
    assert (
        page.visible("plotCard.runPlot").property("accessibleTitle") == "Ids against Vg"
    )
    chooser = page.visible("plotCard.plotChooser")
    entries = chooser.property("model").toVariant()
    assert [e["text"] for e in entries] == ["Ids against Vg", "Ig against Vg"]
    assert [e["keys"] for e in entries] == [
        ["Alt 1"],
        ["Alt 2"],
    ]  # the keys that choose
    switch = page.visible("plotCard.logSwitch")
    assert switch.property("keys").toVariant() == ["L"]


def test_the_plot_gets_the_points_as_they_arrive(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    arrive(page, 60)
    until(
        lambda: [p["feed"].count for p in page.run.plots] == [60, 60], what="the points"
    )
    page.screen.shown.settle()
    assert plot_count(page) == 60
    arrive(page, 61)
    until(lambda: plot_count(page) == 61, what="one more")


def test_alt_digits_choose_the_plot_and_the_bridge_follows(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    on_plot(page)
    screen.shown.key(Qt.Key.Key_2, Qt.KeyboardModifier.AltModifier)
    until(lambda: page.run.plot == 1, what="the second plot")
    screen.shown.settle()
    assert (
        page.visible("plotCard.runPlot").property("accessibleTitle") == "Ig against Vg"
    )
    assert plot_count(page) == 47
    assert page.visible("plotCard.plotChooser").property("currentValue") == 1
    screen.shown.key(Qt.Key.Key_1, Qt.KeyboardModifier.AltModifier)
    until(lambda: page.run.plot == 0, what="the first plot")
    screen.shown.key(Qt.Key.Key_9, Qt.KeyboardModifier.AltModifier)  # no ninth plot
    screen.shown.settle()
    assert page.run.plot == 0


def test_alt_digits_choose_the_plot_from_a_field_too(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    type_in(page, NOTES, "n")
    page.screen.shown.key(Qt.Key.Key_2, Qt.KeyboardModifier.AltModifier)
    until(lambda: page.run.plot == 1, what="the second plot")
    assert page.visible("details.notesField.field").property("text") == "n"


def test_the_log_switch_and_l_turn_the_log_axis_on_and_off(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    feed = page.run.plots[0]["feed"]
    assert feed.logY is False and not page.visible("plotCard.logSwitch").property(
        "checked"
    )
    on_plot(page)
    screen.shown.key(Qt.Key.Key_L)
    until(lambda: feed.logY is True, what="log axis on")
    screen.shown.settle()
    assert page.visible("plotCard.logSwitch").property("checked")
    screen.shown.key(Qt.Key.Key_L)
    until(lambda: feed.logY is False, what="log axis off")
    screen.click(page.visible("plotCard.logSwitch"))
    until(lambda: feed.logY is True, what="the switch")


def test_a_letter_l_typed_in_the_notes_is_text(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    type_in(page, NOTES, "l")
    page.screen.shown.settle()
    assert page.run.plots[0]["feed"].logY is False
    assert page.visible("details.notesField.field").property("text") == "l"


def test_the_log_card_shows_the_lines_and_follows_the_end(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    log = page.visible("logCard.view")
    assert log.property("lineCount") == 4
    assert page.present("logCard.emptyLabel") == []
    for index in range(40):
        say(page, f"Point {index}")
    until(lambda: log.property("lineCount") == 44, what="the lines")
    screen.shown.settle()
    assert log.property("following") and log.property("newLines") == 0
    assert page.run.log.rowCount() == 44


@pytest.mark.parametrize(("state", "lines"), [("running", 4), ("paused", 5)])
def test_the_log_card_draws_its_lines_during_a_run_and_when_paused(
    experiments_screen: Make, state: str, lines: int
) -> None:
    """The delegates exist (the lines are drawn), not only the count the view reports."""
    page = open_run(experiments_screen, state)
    until(lambda: len(page.log_lines()) == lines, what="the lines drawn")
    assert page.visible("logCard.view").property("lineCount") == lines
    assert all(item.property("visible") for item in page.log_lines())


def test_the_log_card_has_its_title_and_switch_in_a_header_row_above_the_list(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running", size=(1400, 800))
    body = page.visible("body")
    title = page.visible("logCard.view.titleLabel").rect_in(body)
    toggle = page.visible("logCard.view.problemsSwitch").rect_in(body)
    lines = page.visible("logCard.view.list").rect_in(body)
    card = page.visible("logCard").rect_in(body)
    assert page.texts_at("logCard.view.titleLabel") == ["Log"]
    assert abs(title.center().y() - toggle.center().y()) <= 2  # one row
    assert toggle.bottom() <= lines.top() + 1 and title.right() <= toggle.left()
    log = page.visible("logCard.view")
    assert card.height() >= log.property("lineHeight") * 6  # about six lines at least


def test_only_warnings_and_errors_keeps_the_problems(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    log = page.visible("logCard.view")
    say(page, "gate is slow", "warning")
    say(page, "smu1 lost", "error")
    until(lambda: log.property("lineCount") == 6, what="the lines")
    toggle = page.visible("logCard.view.problemsSwitch")
    assert toggle.property("label") == "Only warnings and errors"
    screen.focus_on(toggle)  # the page scrolls to the focused control
    screen.shown.settle()
    screen.click(toggle)
    until(lambda: log.property("lineCount") == 2, what="the filter")
    assert log.property("onlyProblems")
    screen.click(toggle)
    until(lambda: log.property("lineCount") == 6, what="every line again")


def test_there_is_no_log_card_before_a_run(experiments_screen: Make) -> None:
    screen = experiments_screen((FORM,), real_open=True)
    page = open_page(screen, FORM.ref)
    assert page.present("logCard.view") == []


def test_the_plot_and_the_log_are_kept_when_the_run_is_paused(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "paused")
    assert (
        plot_count(page) == 47
        and page.visible("logCard.view").property("lineCount") == 5
    )


# 5. the instruments card during a run, and the paused run's outputs


def gate_at(volts: float) -> object:
    """The bench picture with the gate's output at `volts` (what the run last set and read)."""
    gate = bench_fake.role(
        "gate",
        "smu1:a",
        accepted=True,
        readings=(
            ReadingView("voltage", "V", volts, bench_fake.READ_AT),
            ReadingView("current", "A", 1e-9, bench_fake.READ_AT),
        ),
    )
    return bench_fake.view(roles=(gate, bench_fake.role("drain", "smu1:b")))


def test_the_instruments_card_shows_the_roles_the_run_uses_and_what_they_read(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    assert page.role_texts("roleName") == ["gate", "drain"]
    assert page.role_texts("roleChannel") == ["smu1 · channel a", "smu1 · channel b"]
    assert screen.readings() == [
        "set 0.000 V · measured 1.24 pA",
        "set 0.100 V · measured 48.3 nA",
    ]


def test_the_instruments_card_is_compact_two_roles_side_by_side_and_says_in_a_run(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running", size=(1400, 800))
    body = page.visible("body")
    roles = [item.rect_in(body) for item in page.roles()]
    assert len(roles) == 2
    assert roles[0].top() == roles[1].top() and roles[0].right() <= roles[1].left()
    card = page.visible("instrumentsCard").rect_in(body)
    assert card.height() <= 150  # a role is a name, a limits line and a readings line
    assert page.texts_at("instrumentsCard.inRunLabel") == ["in a run"]
    assert page.texts_at("instrumentsCard.simulatedTag") == ["Simulated"]
    assert page.role_texts("roleSimulated") == []


def test_the_readings_follow_the_bench_while_the_run_goes(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    screen.show(
        gate_at(2.5),
        lambda: screen.readings()[0] == "set 2.500 V · measured 1.00 nA",
    )
    assert page.role_texts("roleName") == ["gate", "drain"]


def test_a_run_going_says_nothing_about_outputs(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    assert page.present("header.pausedLine") == []


def test_a_paused_run_says_where_its_outputs_stay_in_amber(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "paused", bench="accepted")
    screen = page.screen
    screen.show(
        gate_at(3.0),
        lambda: (
            page.present("header.pausedLine")
            and page.visible("header.pausedLine")
            .property("text")
            .startswith("Paused · gate at 3.000 V")
        ),
    )
    assert (
        page.says("header.pausedLine") == "Paused · gate at 3.000 V, drain at 0.100 V"
    )
    assert (
        page.visible("header.pausedLine").property("color").name() == "#9a5b00"
    )  # the amber text


def test_the_line_goes_when_the_run_is_resumed(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "paused")
    screen = page.screen
    assert len(page.present("header.pausedLine")) == 1
    screen.click(page.visible("header.pauseButton"))  # Resume
    until(lambda: calls(page, "resume") == 1, what="the resume")
    go(page, "running")
    assert page.present("header.pausedLine") == []


# 6. focus through the state changes, and geometry


def test_the_focus_in_the_notes_stays_through_every_state_change(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    type_in(page, NOTES, "kept")
    assert page.has_focus(NOTES)
    for state in ("paused", "running", "stopping", "making-safe"):
        go(page, state)
        assert page.has_focus(NOTES), state
        assert page.visible("details.notesField.field").property("text") == "kept", (
            state
        )
    assert screen.shown.focus_item() is not None


def test_the_focus_on_a_header_button_is_not_lost_when_the_buttons_change(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    screen.focus_on(page.visible("header.pauseButton"))
    go(page, "paused")  # Pause becomes Resume: the same button
    assert page.has_focus("header.pauseButton")
    go(page, "running")
    assert page.has_focus("header.pauseButton")
    assert screen.shown.focus_item() is not None


@pytest.mark.parametrize("state", ["running", "paused"])
@pytest.mark.parametrize("size", [(960, 600), (1120, 700), (1400, 800)])
def test_a_run_going_fits_the_window(
    experiments_screen: Make, state: str, size: tuple[int, int]
) -> None:
    page = open_run(experiments_screen, state, size=size)
    screen = page.screen
    inside_window(screen)
    body = page.visible("body")
    plot = page.visible("plotCard").rect_in(body)
    instruments = page.visible("instrumentsCard").rect_in(body)
    params = page.visible("paramsCard").rect_in(body)
    assert (
        params.right() <= plot.left() + 1 and params.right() <= instruments.left() + 1
    )
    assert plot.bottom() <= instruments.top() + 1  # the right column does not overlap
    for name in ("pauseButton", "stopButton"):
        button = page.visible(f"header.{name}")
        assert button.property("implicitWidth") <= button.width() + 2
    screen.focus_on(page.visible("details.notesField.field"))
    screen.shown.settle()
    notes = page.visible("details.notesField.field").rect_in(body)
    assert notes.top() >= -1 and notes.bottom() <= body.height() + 1
    inside_window(screen)
