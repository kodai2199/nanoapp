"""The page of an experiment while a run goes (M6 step 9, part C, first half): the form locked and the
state in words, Pause / Resume / Stop and their keys, the progress, the live plot and log, the instruments
card, focus through every state change and geometry. Italian is not asserted (part F). The states are the
fake's (`tools.fakes.run`): `starting running running-noprogress paused stopping making-safe`."""

from __future__ import annotations


from dataclasses import replace

import pytest
from nanoapp_core.live.views import ReadingView
from nanoapp_core.runcontrol import Request
from PySide6.QtCore import QMetaObject, Qt

from tools.fakes import instruments as instruments_fake
from tools.fakes import run as run_fake
from tests.harness.screen import accessible
from tests.bridges_support import until
from tests.harness.page import go, open_run, PageScreen, unfold
from tests.harness.experiments import Make
from tests.harness.screen import ctrl_cap
from tests.screens.test_experiment_page import inside_window

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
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


def test_the_parameters_and_name_and_sample_are_locked_and_the_card_says_so(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    unfold(page)
    inputs = page.inputs()
    assert len(inputs) >= 5
    assert not any(h.property("enabled") for h in inputs)
    assert not page.visible("details.nameField.field").property("enabled")
    assert not page.visible("details.sampleField.field").property("enabled")
    # the untitled card has no corner: the lock shows as the fields being off, and the card folded
    assert page.texts_at("paramsCard.parametersCorner") == []
    assert page.present("form.resetButton") == []  # nothing to put back in a run


def test_nothing_typed_in_a_locked_field_reaches_the_bridge(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    unfold(page)
    screen = page.screen
    before = (dict(page.run.values), page.run.name, page.run.sample)
    screen.focus_on(page.inputs()[0])
    screen.shown.type("9")
    screen.shown.settle()
    assert (dict(page.run.values), page.run.name, page.run.sample) == before


def test_the_notes_stay_editable_and_reach_the_bridge(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    unfold(page)
    screen = page.screen
    notes = page.visible("details.notesField.field")
    assert notes.property("enabled") and not notes.property("readOnly")
    type_in(page, NOTES, "warm start")
    typed = ("set_notes", run_fake.FOLDER, "warm start")
    assert typed not in page.calls  # kept when the field is left
    screen.shown.key(Qt.Key.Key_Tab)
    until(lambda: typed in page.calls, what="the notes")
    assert page.texts_at("details.fieldsCorner") == ["· Notes stay editable"]


def test_a_note_not_left_when_a_queue_goes_on_is_said_for_the_run_before(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    unfold(page)
    type_in(page, NOTES, "first chip: bubble")
    kept = []
    page.screen.shown.bridges.runs.noted.connect(lambda *told: kept.append(told))
    after = run_fake.FOLDER.with_name("after")
    request = Request(run_fake.REF, {}, notes="chip B")
    control = page.run._hub.control
    view = run_fake.run_view(run="after", folder=after, started=99.0, request=request)
    control.scene = replace(control.scene, view=view)
    control.on_change()
    until(lambda: page.run.view["folder"] == str(after), what="the next run")
    page.screen.settle()
    assert kept == [(str(run_fake.FOLDER), "first chip: bubble")]
    page.screen.shown.key(Qt.Key.Key_Tab)  # the sentence is over
    page.screen.settle()
    assert len(kept) == 1
    assert page.visible(NOTES).property("text") == "chip B" == page.run.notes


def test_pause_is_a_plain_button_stop_the_strong_one_and_notes_look_live(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    unfold(page)
    pause, stop = page.visible("header.pauseButton"), page.visible("header.stopButton")
    assert pause.property("variant") == "plain" and not pause.property("large")
    assert stop.property("variant") == "danger" and stop.property("large")
    assert page.texts_at("header.stopHint") == ["Stop: outputs go to zero"]
    assert page.visible("details.notesField").property("lively") is True
    assert page.visible("details.nameField").property("lively") is None
    go(page, "stopped")
    assert page.present("header.stopHint") == []
    assert page.visible("details.notesField").property("lively") is False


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
    assert page.present("form.startButton") == []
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
    unfold(page)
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


# 4. the live plot and the log card


def plot_count(page: PageScreen) -> int:
    return int(page.visible("plotCard.runPlot").property("count"))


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
        page.visible("plotCard.runPlot").property("accessibleTitle") == "ids against Vg"
    )
    chooser = page.visible("plotCard.plotChooser")
    entries = chooser.property("model").toVariant()
    assert [e["text"] for e in entries] == ["i_ds against V_g", "i_g against V_g"]
    assert [e["keys"] for e in entries] == [
        ["Alt 1"],
        ["Alt 2"],
    ]  # the keys that choose
    switch = page.visible("plotCard.logSwitch")
    assert switch.property("keys").toVariant() == ["L"]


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
        page.visible("plotCard.runPlot").property("accessibleTitle") == "ig against Vg"
    )
    assert plot_count(page) == 47
    assert page.visible("plotCard.plotChooser").property("currentValue") == 1
    screen.shown.key(Qt.Key.Key_1, Qt.KeyboardModifier.AltModifier)
    until(lambda: page.run.plot == 0, what="the first plot")
    screen.shown.key(Qt.Key.Key_9, Qt.KeyboardModifier.AltModifier)  # no ninth plot
    screen.shown.settle()
    assert page.run.plot == 0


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


# 5. the instruments card during a run, and the paused run's outputs


def gate_at(volts: float) -> object:
    """The instruments picture with the gate's output at `volts` (what the run last set and read)."""
    gate = instruments_fake.role(
        "gate",
        "smu1:a",
        accepted=True,
        readings=(
            ReadingView("voltage", "V", volts, instruments_fake.READ_AT),
            ReadingView("current", "A", 1e-9, instruments_fake.READ_AT),
        ),
    )
    return instruments_fake.view(roles=(gate, instruments_fake.role("drain", "smu1:b")))


def test_the_readings_follow_the_instruments_while_the_run_goes(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    screen = page.screen
    screen.show(
        gate_at(2.5),
        lambda: screen.readings()[0] == "gate 2.500 V · 1.00 nA",
    )


# 6. focus through the state changes, and geometry


@pytest.mark.parametrize("state", ["running", "paused"])
@pytest.mark.parametrize("size", [(960, 600), (1120, 700), (1400, 800)])
def test_a_run_going_fits_the_window(
    experiments_screen: Make, state: str, size: tuple[int, int]
) -> None:
    page = open_run(experiments_screen, state, size=size)
    unfold(page)
    screen = page.screen
    inside_window(screen)
    body = page.visible("body")
    plot = page.visible("plotCard").rect_in(body)
    setup = page.visible("form.setup").rect_in(body)
    assert setup.bottom() <= plot.top() + 1  # one column: the form, then the plot
    assert plot.right() <= body.width() + 1
    for name in ("pauseButton", "stopButton"):
        button = page.visible(f"header.{name}")
        assert button.property("implicitWidth") <= button.width() + 2
    screen.focus_on(page.visible("details.notesField.field"))
    screen.shown.settle()
    notes = page.visible("details.notesField.field").rect_in(body)
    assert notes.top() >= -1 and notes.bottom() <= body.height() + 1
    inside_window(screen)


def test_the_notes_typed_as_the_queue_starts_a_run_stay_in_sight(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running", size=(1120, 700))
    unfold(page)
    screen, run, body = page.screen, page.run, page.visible("body")
    screen.shown.bridges.queue.assign(on=True)
    plan = run.runPlan
    run._set(runPlan={})  # the run before's went, this one's is asked
    screen.settle()
    short = body.property("contentHeight")
    screen.focus_on(page.visible(NOTES))
    run._set(runPlan=plan)
    screen.wait(lambda: body.property("contentHeight") > short, "the plan back")
    screen.settle()
    notes = page.visible(NOTES).rect_in(body)
    assert notes.top() >= -1 and notes.bottom() <= body.height() + 1


def test_ctrl_full_stop_works_from_the_notes_too(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    unfold(page)
    type_in(page, NOTES, "x")
    page.screen.shown.key(Qt.Key.Key_Period, Qt.KeyboardModifier.ControlModifier)
    until(lambda: calls(page, "stop") == 1, what="stop")
    assert page.visible("details.notesField.field").property("text") == "x"


def test_a_run_folds_the_set_up_sections_and_their_open_form_is_read_only(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    sections = [page.handle(f"form.{name}") for name in ("connections", "setup")]
    assert all(s.property("folded") and not s.property("opened") for s in sections)
    assert not any(s.property("open") for s in sections)
    unfold(page)
    assert all(s.property("opened") and s.property("open") for s in sections)
    # opened, they only show: nothing in them takes an edit
    assert not any(h.property("enabled") for h in page.inputs())
    assert page.run.locked


@pytest.mark.parametrize(
    "button", ["header.stopButton", "header.pauseButton", "plotCard.runPlot"]
)
def test_space_pauses_whatever_button_has_the_focus_and_never_stops(
    experiments_screen: Make, button: str
) -> None:
    page = open_run(experiments_screen, "running")
    page.screen.shown.key(Qt.Key.Key_Tab)  # the person moves: the app put it on Stop
    page.screen.focus_on(page.visible(button))
    page.screen.shown.key(Qt.Key.Key_Space)
    until(lambda: calls(page, "pause") == 1, what="pause")
    page.screen.shown.settle()
    assert calls(page, "stop") == 0 and calls(page, "resume") == 0


def test_enter_on_the_focused_stop_stops(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    page.screen.focus_on(page.visible("header.stopButton"))
    page.screen.shown.key(Qt.Key.Key_Return)
    until(lambda: calls(page, "stop") == 1, what="stop")


@pytest.mark.parametrize("popup", ["seriesDialog", "exportMenu"])
def test_space_under_an_open_dialog_or_menu_does_not_pause(
    experiments_screen: Make, popup: str
) -> None:
    page = open_run(experiments_screen, "running")
    dialog = page.handle(f"dialogs.{popup}")
    QMetaObject.invokeMethod(dialog.item(), "open")
    until(lambda: dialog.property("opened"), what="the dialog")
    page.screen.shown.settle()
    page.screen.shown.key(Qt.Key.Key_Space)
    page.screen.shown.settle()
    assert calls(page, "pause") == 0


def test_space_on_a_focused_switch_pauses_and_enter_flips_it(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    switch = page.visible("plotCard.logSwitch")
    page.screen.focus_on(switch)
    before = switch.property("checked")
    page.screen.shown.key(Qt.Key.Key_Space)
    until(lambda: calls(page, "pause") == 1, what="pause")
    page.screen.shown.settle()
    assert switch.property("checked") is before
    page.screen.shown.key(Qt.Key.Key_Return)
    page.screen.shown.settle()
    assert switch.property("checked") is not before


def test_space_resumes_a_paused_run_with_stop_in_focus(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "paused")
    page.screen.shown.key(Qt.Key.Key_Tab)  # the person moves: the app put it on Stop
    page.screen.focus_on(page.visible("header.stopButton"))
    page.screen.shown.key(Qt.Key.Key_Space)
    until(lambda: calls(page, "resume") == 1, what="resume")
    page.screen.shown.settle()
    assert calls(page, "stop") == 0


def test_space_as_the_run_ends_starts_nothing(experiments_screen: Make) -> None:
    """The person reaches for "Space: pause" as the run ends by itself: the focus moved to Start."""
    page = open_run(experiments_screen, "running")
    page.screen.focus_on(page.visible("header.stopButton"))
    go(page, "done")
    page.screen.wait(lambda: page.run.view["state"] == "done", "ended", timeout=30_000)
    page.screen.shown.settle()
    start = page.visible("header.startButton")
    until(lambda: start.property("activeFocus"), what="the focus on Start")
    before = calls(page, "start")
    page.screen.shown.key(Qt.Key.Key_Space)
    page.screen.shown.settle()
    assert calls(page, "start") == before
    page.screen.shown.key(Qt.Key.Key_Return)
    until(lambda: calls(page, "start") == before + 1, what="Enter starts")
