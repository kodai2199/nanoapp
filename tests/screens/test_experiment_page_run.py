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
from tests.bench_screen_support import accessible
from tests.bridges_support import until
from tests.experiment_page_support import FORM, PageScreen, go, open_page, open_run
from tests.experiments_screen_support import ExperimentsScreen, Make
from tests.key_support import ctrl_cap
from tests.screens.test_experiment_page import inside_window

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.experiments_screen_support",
)

WORDS = {
    "starting": "Starting",
    "running": "Running",
    "paused": "Paused",
    "stopping": "Stopping",
    "making-safe": "Bringing instruments safe",
}


def type_in(screen: ExperimentsScreen, name: str, text: str) -> None:
    screen.focus_on(screen.one(name))
    screen.shown.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    screen.shown.type(text)


# 1. the locked form and the state in words


@pytest.mark.parametrize("state", list(WORDS))
def test_the_tag_says_the_state_in_words(experiments_screen: Make, state: str) -> None:
    page = open_run(experiments_screen, state)
    assert page.text("stateTag") == WORDS[state]
    assert page.run.locked


def test_the_tag_follows_the_state_through_a_run(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    for state in ("paused", "running", "stopping", "making-safe"):
        go(page, state)
        assert page.text("stateTag") == WORDS[state], state


def test_the_parameters_and_name_and_sample_are_locked_and_the_card_says_so(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    inputs = page.inputs()
    assert len(inputs) >= 5
    assert not any(h.property("enabled") for h in inputs)
    assert not screen.one("runNameInput").property("enabled")
    assert not screen.one("runSampleInput").property("enabled")
    assert screen.texts("parametersCorner") == ["Locked while measuring"]
    assert screen.items("defaultsButton") == []  # nothing to put back in a run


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
    notes = screen.one("runNotesInput")
    assert notes.property("enabled") and not notes.property("readOnly")
    type_in(screen, "runNotesInput", "warm start")
    assert ("set_notes", "warm start") not in page.calls  # kept when the field is left
    screen.shown.key(Qt.Key.Key_Tab)
    until(lambda: ("set_notes", "warm start") in page.calls, what="the notes")
    assert screen.texts("fieldsCorner") == ["Notes stay editable"]


def test_pause_is_a_plain_button_stop_the_strong_one_and_notes_look_live(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    pause, stop = screen.one("pauseButton"), screen.one("stopButton")
    assert pause.property("variant") == "plain" and not pause.property("large")
    assert stop.property("variant") == "danger" and stop.property("large")
    assert screen.texts("stopHint") == ["Stop: outputs go to zero"]
    assert screen.one("runNotes").property("lively") is True
    assert screen.one("runNameField").property("lively") is None
    go(page, "stopped")
    assert screen.items("stopHint") == []
    assert screen.one("runNotes").property("lively") is False


def test_the_form_unlocks_when_the_run_is_over_and_the_card_goes_quiet(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    go(page, "stopped")
    screen = page.screen
    assert not page.run.locked
    assert all(h.property("enabled") for h in page.inputs())
    assert screen.items("parametersCorner") == []
    assert screen.texts("fieldsCorner") == []
    assert page.text("stateTag") != "Running"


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
    page.screen.focus_on(page.screen.one("runPlot"))


@pytest.mark.parametrize("state", list(WORDS))
def test_start_is_replaced_by_pause_and_stop_and_stop_works_in_every_state(
    experiments_screen: Make, state: str
) -> None:
    page = open_run(experiments_screen, state)
    screen = page.screen
    assert screen.items("startButton") == []
    assert screen.items("startLine") == []
    pause = screen.one("pauseButton")
    assert pause.property("text") == ("Resume" if state == "paused" else "Pause")
    assert bool(pause.property("enabled")) is CAN_PAUSE[state]
    assert screen.one("stopButton").property("text") == "Stop"
    assert screen.one("stopButton").property("enabled")
    assert "Space" in accessible(pause, "Description")
    assert ctrl_cap(".") in accessible(screen.one("stopButton"), "Description")


def test_the_buttons_reach_pause_resume_and_stop(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    screen.click(screen.one("pauseButton"))
    until(lambda: calls(page, "pause") == 1, what="pause")
    go(page, "paused")
    assert screen.one("pauseButton").property("text") == "Resume"
    screen.click(screen.one("pauseButton"))
    until(lambda: calls(page, "resume") == 1, what="resume")
    screen.click(screen.one("stopButton"))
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
    type_in(screen, "runNotesInput", "a")
    screen.shown.key(Qt.Key.Key_Space)
    screen.shown.type("b")
    screen.shown.settle()
    assert screen.one("runNotesInput").property("text") == "a b"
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
    type_in(page.screen, "runNotesInput", "x")
    page.screen.shown.key(Qt.Key.Key_Period, Qt.KeyboardModifier.ControlModifier)
    until(lambda: calls(page, "stop") == 1, what="stop")
    assert page.screen.one("runNotesInput").property("text") == "x"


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
    assert screen.one("startButton").property("text") == "Start"
    assert screen.items("pauseButton") == [] and screen.items("stopButton") == []


# 3. the progress above the plot


def progress(page: PageScreen) -> tuple[str, str, str]:
    bar = page.screen.one("runProgress")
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
    bar = page.screen.one("runProgress")
    assert bar.property("value") == pytest.approx(47 / 81)
    assert bar.property("barShown")
    top = bar.item().mapToItem(page.screen.root(), 0, 0).y()
    plot = page.screen.one("runPlot").item().mapToItem(page.screen.root(), 0, 0).y()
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
    bar = page.screen.one("runProgress")
    assert not bar.property("barShown")
    assert page.screen.items("bar") == []
    page.clock[0] += 3
    page.run._watch.tick()
    until(lambda: progress(page)[1] == "00:41 elapsed", what="the tick")
    assert progress(page)[2] == ""


def test_a_run_that_starts_says_nothing_it_does_not_know(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "starting")
    assert progress(page) == ("0 points", "00:00 elapsed", "")
    assert not page.screen.one("runProgress").property("barShown")


@pytest.mark.parametrize("state", ["paused", "stopping", "making-safe"])
def test_the_progress_stays_while_a_run_is_held_or_ending(
    experiments_screen: Make, state: str
) -> None:
    page = open_run(experiments_screen, state)
    assert progress(page)[0] == "47 of 81 points"
    assert page.screen.one("runProgress").property("barShown")


def test_there_is_no_progress_before_a_run(experiments_screen: Make) -> None:
    screen = experiments_screen((FORM,), real_open=True)
    open_page(screen, FORM.ref)
    assert screen.items("runProgress") == []


# 4. the live plot and the log card


def plot_count(page: PageScreen) -> int:
    return int(page.screen.one("runPlot").property("count"))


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
    screen = page.screen
    assert not screen.one("runPlotCard").property("idle")
    assert screen.items("idleText") == [] and screen.items("idleTitle") == []
    assert [p["feed"].count for p in page.run.plots] == [47, 47]
    assert plot_count(page) == 47
    assert screen.one("runPlot").property("accessibleTitle") == "Ids against Vg"
    chooser = screen.one("plotChooser")
    entries = chooser.property("model").toVariant()
    assert [e["text"] for e in entries] == ["Ids against Vg", "Ig against Vg"]
    assert [e["keys"] for e in entries] == [
        ["Alt 1"],
        ["Alt 2"],
    ]  # the keys that choose
    switch = screen.one("logSwitch")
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
    assert screen.one("runPlot").property("accessibleTitle") == "Ig against Vg"
    assert plot_count(page) == 47
    assert screen.one("plotChooser").property("currentValue") == 1
    screen.shown.key(Qt.Key.Key_1, Qt.KeyboardModifier.AltModifier)
    until(lambda: page.run.plot == 0, what="the first plot")
    screen.shown.key(Qt.Key.Key_9, Qt.KeyboardModifier.AltModifier)  # no ninth plot
    screen.shown.settle()
    assert page.run.plot == 0


def test_alt_digits_choose_the_plot_from_a_field_too(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    type_in(page.screen, "runNotesInput", "n")
    page.screen.shown.key(Qt.Key.Key_2, Qt.KeyboardModifier.AltModifier)
    until(lambda: page.run.plot == 1, what="the second plot")
    assert page.screen.one("runNotesInput").property("text") == "n"


def test_the_log_switch_and_l_turn_the_log_axis_on_and_off(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    feed = page.run.plots[0]["feed"]
    assert feed.logY is False and not screen.one("logSwitch").property("checked")
    on_plot(page)
    screen.shown.key(Qt.Key.Key_L)
    until(lambda: feed.logY is True, what="log axis on")
    screen.shown.settle()
    assert screen.one("logSwitch").property("checked")
    screen.shown.key(Qt.Key.Key_L)
    until(lambda: feed.logY is False, what="log axis off")
    screen.click(screen.one("logSwitch"))
    until(lambda: feed.logY is True, what="the switch")


def test_a_letter_l_typed_in_the_notes_is_text(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    type_in(page.screen, "runNotesInput", "l")
    page.screen.shown.settle()
    assert page.run.plots[0]["feed"].logY is False
    assert page.screen.one("runNotesInput").property("text") == "l"


def test_the_log_card_shows_the_lines_and_follows_the_end(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    log = screen.one("runLog")
    assert log.property("lineCount") == 4
    assert screen.items("runLogEmpty") == []
    for index in range(40):
        say(page, f"Point {index}")
    until(lambda: log.property("lineCount") == 44, what="the lines")
    screen.shown.settle()
    assert log.property("following") and log.property("newLines") == 0
    assert page.run.log.rowCount() == 44


@pytest.mark.parametrize(("state", "lines"), [("running", 4), ("paused", 5)])
def test_the_log_card_draws_its_lines_during_a_run_and_when_held(
    experiments_screen: Make, state: str, lines: int
) -> None:
    """The delegates exist (the lines are drawn), not only the count the view reports."""
    page = open_run(experiments_screen, state)
    screen = page.screen
    until(lambda: len(screen.items("lineText")) == lines, what="the lines drawn")
    assert screen.one("runLog").property("lineCount") == lines
    assert all(item.property("visible") for item in screen.items("lineText"))


def test_the_log_card_has_its_title_and_switch_in_a_header_row_above_the_list(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running", size=(1400, 800))
    screen = page.screen
    body = screen.one("experimentBody")
    title = screen.one("logTitle").rect_in(body)
    toggle = screen.one("onlyProblems").rect_in(body)
    lines = screen.one("lines").rect_in(body)
    card = screen.one("runLogCard").rect_in(body)
    assert screen.texts("logTitle") == ["Log"]
    assert abs(title.center().y() - toggle.center().y()) <= 2  # one row
    assert toggle.bottom() <= lines.top() + 1 and title.right() <= toggle.left()
    log = screen.one("runLog")
    assert card.height() >= log.property("lineHeight") * 6  # about six lines at least


def test_only_warnings_and_errors_keeps_the_problems(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    log = screen.one("runLog")
    say(page, "gate is slow", "warning")
    say(page, "smu1 lost", "error")
    until(lambda: log.property("lineCount") == 6, what="the lines")
    toggle = screen.one("onlyProblems")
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
    open_page(screen, FORM.ref)
    assert screen.items("runLog") == []


def test_the_plot_and_the_log_are_kept_when_the_run_is_held(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "paused")
    assert (
        plot_count(page) == 47 and page.screen.one("runLog").property("lineCount") == 5
    )


# 5. the instruments card during a run, and the held run's outputs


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
    assert screen.texts("roleName") == ["gate", "drain"]
    assert screen.texts("roleChannel") == ["smu1 · channel a", "smu1 · channel b"]
    assert screen.texts("roleReadings") == [
        "set 0.000 V · measured 1.24 pA",
        "set 0.100 V · measured 48.3 nA",
    ]


def test_the_instruments_card_is_compact_two_roles_side_by_side_and_says_in_a_run(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running", size=(1400, 800))
    screen = page.screen
    body = screen.one("experimentBody")
    roles = [item.rect_in(body) for item in screen.items("runRole")]
    assert len(roles) == 2
    assert roles[0].top() == roles[1].top() and roles[0].right() <= roles[1].left()
    card = screen.one("runInstrumentsCard").rect_in(body)
    assert card.height() <= 150  # a role is a name, a limits line and a readings line
    assert screen.texts("instrumentsInRun") == ["in a run"]
    assert screen.texts("instrumentsSimulated") == ["Simulated"]
    assert screen.texts("roleSimulated") == []


def test_the_readings_follow_the_bench_while_the_run_goes(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    screen.show(
        gate_at(2.5),
        lambda: screen.texts("roleReadings")[0] == "set 2.500 V · measured 1.00 nA",
    )
    assert screen.texts("roleName") == ["gate", "drain"]


def test_a_run_going_says_nothing_about_outputs(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    assert page.screen.items("pausedLine") == []


def test_a_held_run_says_where_its_outputs_stay_in_amber(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "paused", bench="accepted")
    screen = page.screen
    screen.show(
        gate_at(3.0),
        lambda: (
            screen.items("pausedLine")
            and screen.one("pausedLine")
            .property("text")
            .startswith("Paused · gate at 3.000 V")
        ),
    )
    assert page.text("pausedLine") == "Paused · gate at 3.000 V, drain at 0.100 V"
    assert (
        screen.one("pausedLine").property("color").name() == "#9a5b00"
    )  # the amber text


def test_the_line_goes_when_the_run_is_resumed(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "paused")
    screen = page.screen
    assert len(screen.items("pausedLine")) == 1
    screen.click(screen.one("pauseButton"))  # Resume
    until(lambda: calls(page, "resume") == 1, what="the resume")
    go(page, "running")
    assert screen.items("pausedLine") == []


# 6. focus through the state changes, and geometry


def focus_name(page: PageScreen) -> str:
    return page.screen.shown.focus_names()[0]


def test_the_focus_in_the_notes_stays_through_every_state_change(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    type_in(screen, "runNotesInput", "kept")
    assert focus_name(page) == "runNotesInput"
    for state in ("paused", "running", "stopping", "making-safe"):
        go(page, state)
        assert focus_name(page) == "runNotesInput", state
        assert screen.one("runNotesInput").property("text") == "kept", state
    assert screen.shown.focus_item() is not None


def test_the_focus_on_a_header_button_is_not_lost_when_the_buttons_change(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    screen.focus_on(screen.one("pauseButton"))
    go(page, "paused")  # Pause becomes Resume: the same button
    assert focus_name(page) == "pauseButton"
    go(page, "running")
    assert focus_name(page) == "pauseButton"
    assert screen.shown.focus_item() is not None


@pytest.mark.parametrize("state", ["running", "paused"])
@pytest.mark.parametrize("size", [(960, 600), (1120, 700), (1400, 800)])
def test_a_run_going_fits_the_window(
    experiments_screen: Make, state: str, size: tuple[int, int]
) -> None:
    page = open_run(experiments_screen, state, size=size)
    screen = page.screen
    inside_window(screen)
    body = screen.one("experimentBody")
    plot = screen.one("runPlotCard").rect_in(body)
    instruments = screen.one("runInstrumentsCard").rect_in(body)
    params = screen.one("runParametersCard").rect_in(body)
    assert (
        params.right() <= plot.left() + 1 and params.right() <= instruments.left() + 1
    )
    assert plot.bottom() <= instruments.top() + 1  # the right column does not overlap
    for name in ("pauseButton", "stopButton"):
        button = screen.one(name)
        assert button.property("implicitWidth") <= button.width() + 2
    screen.focus_on(screen.one("runNotesInput"))
    screen.shown.settle()
    notes = screen.one("runNotesInput").rect_in(body)
    assert notes.top() >= -1 and notes.bottom() <= body.height() + 1
    inside_window(screen)
