"""The page of an experiment after a run (M6 step 9, part C, second half): the result line,
its actions, a run that is not safe, what a run shows on the other sections, one real run by keys,
geometry. States of the fake (`tools.fakes.run`): `done stopped failed notsafe lost awake nosave`
and, for the other sections, `running paused stopping`. Italian is not asserted (part F)."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt

from tools.fakes import run as run_fake
from nanoapp.bridges import run as run_module
from tests.bridges_support import act, until
from tests.harness.page import go, open_run, PageScreen
from tests.harness.experiments import Make
from tests.screens.test_experiment_page import inside_window, type_over

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)

NOTES = "details.notesField.field"


def verdict(page: PageScreen) -> str:
    return str(page.visible("plotCard.runResult.verdictLabel").property("text"))


def detail(page: PageScreen) -> str:
    # the separator shows only while the detail sits beside the verdict, so the width decides: without it
    return str(
        page.visible("plotCard.runResult.detailLabel").property("text")
    ).removeprefix("· ")


def calls(page: PageScreen, name: str) -> int:
    return len([c for c in page.calls if c[0] == name])


def type_in(page: PageScreen, path: str, text: str) -> None:
    page.screen.focus_on(page.visible(path))
    page.screen.shown.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    page.screen.shown.type(text)


@pytest.fixture
def seen(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, list[Any]]:
    """What reaches the outside from the Run bridge: files written, folders shown, text copied."""
    found: dict[str, list[Any]] = {"export": [], "show": [], "copy": []}

    def write(folder: Path, kind: str, *_more: Any) -> list[str]:
        found["export"].append(kind)
        return [str(tmp_path / f"exports.{kind}")]

    def show(folder: Path, *_more: Any) -> bool:
        found["show"].append(Path(folder))
        return True

    monkeypatch.setattr(run_module, "_write_export", write)
    monkeypatch.setattr(run_module, "show_folder", show)
    monkeypatch.setattr(run_module, "copy_text", found["copy"].append)
    return found


# 1. the result line

OUTCOMES = {
    "done": (
        "Done",
        "Done",
        "· 81 points · 01:04 · outputs at zero · saved as CSV and PNG",
    ),
    "stopped": (
        "Stopped",
        "Stopped",
        "· 47 points · outputs at zero · saved as CSV and PNG",
    ),
    "failed": (
        "Failed",
        "Stopped by an error",
        "· outputs at zero · 47 points saved",
    ),
    "nosave": (
        "Failed",
        "Stopped by an error",
        "· outputs at zero · 47 points saved",
    ),
    "lost": (
        "Failed",
        "Stopped by an error",
        "· outputs at zero · 46 points saved",
    ),
}


@pytest.mark.parametrize("state", list(OUTCOMES))
def test_the_result_line_and_the_tag_say_how_the_run_ended(
    experiments_screen: Make, state: str
) -> None:
    tag, words, rest = OUTCOMES[state]
    page = open_run(experiments_screen, state)
    assert page.says("header.stateTag") == tag
    assert verdict(page) == words
    assert detail(page) == rest.removeprefix("· ")


@pytest.mark.parametrize("state", list(OUTCOMES))
def test_the_form_unlocks_and_the_plot_stays_when_the_run_is_over(
    experiments_screen: Make, state: str
) -> None:
    page = open_run(experiments_screen, state)
    assert not page.run.locked and not page.run.busy
    assert all(h.property("enabled") for h in page.inputs())
    assert page.visible("details.nameField.field").property("enabled")
    assert page.present("header.startLine") == [] or state == "lost"
    plot = page.visible("plotCard.runPlot")
    assert plot.property("visible") and plot.property("feed").property("count") > 0
    assert page.present("plotCard.runProgress") == []
    assert len(page.present("plotCard.runResult")) == 1


def test_a_failure_has_details_and_copy_details(
    experiments_screen: Make, seen: dict[str, list[Any]]
) -> None:
    page = open_run(experiments_screen, "failed")
    screen = page.screen
    assert page.present("plotCard.detailsBlock") == []
    screen.click(page.visible("plotCard.detailsButton"))
    block = page.visible("plotCard.detailsBlock")
    assert block.property("visible")
    assert "ZeroDivisionError" in page.run.result["errorDetail"]
    # the error itself is only here, never in the headline
    assert "division by zero" in str(page.visible("plotCard").property("details"))
    assert "division" not in verdict(page)
    # one labelled line per fact, the experiment's file and line among them
    names = page.fact_texts("factName")
    values = page.fact_texts("factValue")
    assert names == ["Error", "Message", "File", "Line"], names
    assert values == [
        "ZeroDivisionError",
        "division by zero",
        "transfer_curve.py",
        "12",
    ]
    assert page.present("plotCard.detailsText") == []
    screen.click(page.visible("plotCard.copyDetailsButton"))
    until(lambda: len(seen["copy"]) == 1, what="the details on the clipboard")
    assert run_fake.RAISED in seen["copy"][0] and "ZeroDivisionError" in seen["copy"][0]
    screen.click(page.visible("plotCard.detailsButton"))
    assert page.present("plotCard.detailsBlock") == []


@pytest.mark.parametrize("state", ["done", "stopped"])
def test_only_a_failure_has_details(experiments_screen: Make, state: str) -> None:
    page = open_run(experiments_screen, state)
    assert page.present("plotCard.detailsButton") == []
    assert page.present("plotCard.copyDetailsButton") == []


def test_the_export_problems_are_told_instead_of_the_files(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done")
    control = page.screen.seams.controls[-1]
    from dataclasses import replace

    view = replace(
        control.scene.view,
        exported=(),
        export_problems=("Could not write the PNG: no space left",),
    )
    control.scene = replace(control.scene, view=view)
    control.on_change()
    until(
        lambda: (
            page.run.result["exportProblems"]
            == ["Could not write the PNG: no space left"]
        ),
        what="the export problem",
    )
    page.screen.shown.settle()
    assert "Could not write the PNG: no space left" in detail(page)
    assert "saved as" not in detail(page)


def test_the_result_line_says_exporting_until_the_files_are_written(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done")
    control = page.screen.seams.controls[-1]
    done = control.scene.view

    def show(**changes: Any) -> None:
        control.scene = replace(control.scene, view=replace(done, **changes))
        control.on_change()

    show(exporting=True, exported=())
    until(lambda: page.run.result["exporting"] is True, what="the exports going")
    page.screen.shown.settle()
    assert detail(page).endswith("Exporting…")
    assert "saved as" not in detail(page)
    show(exporting=False)
    until(lambda: page.run.result["exporting"] is False, what="the exports done")
    page.screen.shown.settle()
    assert detail(page).endswith("saved as CSV and PNG")
    assert "Exporting" not in detail(page)


def test_the_state_tag_is_back_to_ready_words_after_a_new_run_begins(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done")
    go(page, "running")
    assert page.says("header.stateTag") == "Running"
    assert page.present("plotCard.runResult") == [] or not page.visible(
        "plotCard.runResult"
    ).property("visible")


def test_the_awake_warning_is_said_quietly_on_the_page_and_in_the_status_line(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "awake")
    sentence = page.run.awakeProblem
    assert sentence.startswith("The PC could not be kept awake")
    assert page.texts_at("awakeLine") == [sentence]
    assert page.visible("shell.statusLine.awakeLabel").property("text") == sentence
    assert (
        page.says("header.stateTag") == "Running"
    )  # a warning, not a state of the run


def test_nothing_is_said_about_sleep_when_the_pc_is_held_awake(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    assert page.present("awakeLine") == []
    assert page.present("shell.statusLine.awakeLabel") == []


# 2. the actions


def starts(page: PageScreen) -> list[Any]:
    return [c[1] for c in page.calls if c[0] == "start"]


def test_after_a_run_the_button_is_start_and_runs_the_form_as_it_shows(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done")
    screen = page.screen
    button = page.visible("header.startButton")
    assert button.property("text") == "Start" and button.property("enabled")
    assert "again" not in page.says("header.startButton").lower()
    shown = dict(page.run.values), page.run.name, page.run.sample, page.run.notes
    screen.focus_on(button)
    screen.shown.key(Qt.Key.Key_Return)
    until(lambda: calls(page, "start") == 1, what="the second start")
    request = starts(page)[0]
    assert request.experiment == run_fake.REF
    assert (request.values, request.name, request.sample, request.notes) == shown


@pytest.mark.parametrize("by", ["enter", "ctrl-enter", "click"])
def test_after_a_run_a_changed_value_is_what_start_runs_and_what_the_form_keeps(
    experiments_screen: Make, by: str
) -> None:
    page = open_run(experiments_screen, "done")
    screen = page.screen
    type_over(page, 0, "0.7")
    until(lambda: page.run.values["vds"] == "0.7", what="the value typed")
    until(lambda: page.run.canStart, what="the form checked")
    button = page.visible("header.startButton")
    if by == "click":
        screen.click(button)
    elif by == "enter":
        screen.focus_on(button)
        screen.shown.key(Qt.Key.Key_Return)
    else:
        screen.shown.key(Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    until(lambda: calls(page, "start") == 1, what="the start")
    assert starts(page)[0].values["vds"] == "0.7"
    assert page.run.values["vds"] == "0.7"
    assert str(page.inputs()[0].property("text")) == "0.7"


def test_there_is_no_run_again_on_the_page(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "done")
    assert page.texts_at("header.startButton") == ["Start"]


def test_start_is_not_started_by_a_plain_enter_in_a_field(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done")
    page.screen.focus_on(page.inputs()[0])
    page.screen.shown.key(Qt.Key.Key_Return)
    page.screen.shown.settle()
    assert calls(page, "start") == 0


@pytest.mark.parametrize("state", ["done", "stopped", "failed"])
def test_the_actions_are_beside_the_result_in_every_outcome(
    experiments_screen: Make, state: str
) -> None:
    page = open_run(experiments_screen, state)
    words = {
        "exportButton": "Export as…",
        "showButton": "Show in the file manager",
        "openInRunsButton": "Open in Runs",
    }
    for name, text in words.items():
        assert page.visible(f"side.{name}").property("text") == text, name
    result = page.visible("plotCard.runResult")
    for name in words:
        assert result.contains(page.visible(f"side.{name}").item()), name


EXPORTS = [("csv", []), ("feather", [Qt.Key.Key_Down]), ("png", [Qt.Key.Key_Down] * 2)]


@pytest.mark.parametrize(("kind", "downs"), EXPORTS)
def test_export_offers_csv_feather_and_png_and_reaches_the_bridge(
    experiments_screen: Make,
    seen: dict[str, list[Any]],
    kind: str,
    downs: list[Qt.Key],
) -> None:
    page = open_run(experiments_screen, "done")
    screen = page.screen
    assert not page.run.busy
    screen.click(page.visible("side.exportButton"))
    screen.shown.wait_until(
        lambda: page.handle("dialogs.exportMenu").property("opened"), "the menu"
    )
    for key in downs:
        screen.shown.key(key)
    screen.shown.key(Qt.Key.Key_Return)
    until(lambda: seen["export"] == [kind], what=f"the {kind} export")
    until(lambda: page.present("plotCard.exportNoteLine") != [], what="the export said")
    assert "exports." + kind in str(
        page.visible("plotCard.exportNoteLine").property("text")
    )
    assert page.visible("plotCard.exportNoteShow").property("text") == "Show"


def test_ctrl_e_opens_the_export_menu_and_a_finished_export_can_be_shown(
    experiments_screen: Make, seen: dict[str, list[Any]]
) -> None:
    page = open_run(experiments_screen, "done")
    screen = page.screen
    screen.focus_on(page.visible("header.startButton"))
    screen.shown.key(Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier)
    screen.shown.wait_until(
        lambda: page.handle("dialogs.exportMenu").property("opened"), "the menu"
    )
    screen.shown.key(Qt.Key.Key_Return)
    until(lambda: len(seen["export"]) == 1, what="the export")
    until(lambda: page.present("plotCard.exportNoteShow") != [], what="the Show action")
    screen.click(page.visible("plotCard.exportNoteShow"))
    until(lambda: seen["show"] == [run_fake.FOLDER], what="the folder shown")


def test_the_menu_is_only_there_after_a_run(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "running")
    page.screen.shown.key(Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier)
    page.screen.shown.settle()
    assert not page.handle("dialogs.exportMenu").property("opened")


def test_show_in_the_file_manager_reaches_the_bridge(
    experiments_screen: Make, seen: dict[str, list[Any]]
) -> None:
    page = open_run(experiments_screen, "done")
    page.screen.click(page.visible("side.showButton"))
    until(lambda: seen["show"] == [run_fake.FOLDER], what="the folder shown")


def test_open_in_runs_goes_to_the_section_and_opens_that_run(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done")
    screen = page.screen
    asked: list[tuple[str, str, object]] = []
    screen.shown.bridges.runs.refusedProblem.connect(
        lambda action, problem: asked.append(
            (action, problem["code"], problem["facts"].get("name"))
        )
    )
    screen.click(page.visible("side.openInRunsButton"))
    until(lambda: screen.section() == "runs", what="the Runs section")
    # the fake's folder is not on disk: the Runs bridge says so, naming the folder it was asked for
    until(
        lambda: ("open", "not-found", run_fake.FOLDER.name) in asked, what="Runs.open"
    )


def test_a_refused_action_is_said_in_words(experiments_screen: Make) -> None:
    page = open_run(experiments_screen, "done")
    screen = page.screen
    screen.click(page.visible("side.showButton"))  # the fake's folder is not on disk
    screen.shown.wait_until(lambda: page.present("messageLine") != [], "the refusal")
    text = str(page.visible("messageLine").property("text"))
    assert text.startswith("Could not show it in the file manager")


# 3. a run that is not safe


def test_a_not_safe_ending_says_so_and_the_banner_is_on_every_section(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "notsafe")
    screen = page.screen
    assert page.says("header.stateTag") == "Failed · NOT safe"
    assert detail(page) == "NOT safe · 46 points saved"
    assert verdict(page) == "Stopped by an error"
    for section in ("experiments", "runs"):
        screen.shown.bridges.shell.setSection(section)
        screen.shown.settle()
        banner = page.visible("shell.notSafeBanner")
        assert banner.property("visible")
        assert "gate at 2.000 V" in str(banner.property("text"))
        assert page.visible("shell.notSafeBanner.actionButton").property("text") in (
            "All outputs to 0 V",
            "Try again",
        )
    screen.shown.bridges.shell.setSection("bench")
    screen.shown.settle()
    assert page.visible("shell.bench.banners.notSafeMessage").property("visible")
    assert page.visible("shell.bench.banners.notSafeMessage.actionButton").property(
        "text"
    ) in (
        "All outputs to 0 V",
        "Try again",
    )


def test_the_banner_action_brings_the_outputs_to_zero_from_the_page(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "notsafe")
    screen = page.screen
    before = len([c for c in screen.fake.live.calls if c[0] == "zero"])
    screen.click(page.visible("shell.notSafeBanner.actionButton"))
    until(
        lambda: len([c for c in screen.fake.live.calls if c[0] == "zero"]) > before,
        what="Bench.zero",
    )


def test_start_is_off_with_its_reason_while_the_bench_is_not_safe(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "notsafe")
    assert not page.visible("header.startButton").property("enabled")
    assert (
        page.visible("header.startLine").property("text")
        == "NOT safe: gate may still be live"
    )
    assert page.visible("header.startAction").property("text") == "Go to the bench"
    assert calls(page, "start") == 0 and not page.run.busy


def test_lost_is_a_failure_with_the_outputs_safe_and_no_red_banner(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "lost")
    assert "outputs at zero" in detail(page)
    assert page.present("shell.notSafeBanner") == [] or not page.visible(
        "shell.notSafeBanner"
    ).property("visible")


def test_the_focus_stays_in_the_notes_when_the_run_ends(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    type_in(page, NOTES, "kept")
    go(page, "done")
    assert page.has_focus(NOTES)
    assert page.visible("details.notesField.field").property("text") == "kept"


def test_the_focus_on_stop_goes_to_start_when_the_run_ends(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "running")
    page.screen.focus_on(page.visible("header.stopButton"))
    go(page, "done")
    # the form's check runs off the window's thread: Start is there once it says yes
    page.screen.shown.wait_until(
        lambda: page.has_focus("header.startButton"),
        "the focus on Start",
    )


# 4. geometry: the result line and its actions at the three sizes

SIZES = [(960, 600), (1120, 700), (1400, 800)]


@pytest.mark.parametrize("state", ["done", "failed", "notsafe"])
@pytest.mark.parametrize("size", SIZES)
def test_an_ending_fits_the_window(
    experiments_screen: Make, state: str, size: tuple[int, int]
) -> None:
    page = open_run(experiments_screen, state, size=size)
    screen = page.screen
    if state == "failed":
        screen.click(page.visible("plotCard.detailsButton"))
        assert page.visible("plotCard.detailsBlock").property("visible")
    inside_window(screen)
    body = page.visible("body")
    result = page.visible("plotCard.runResult")
    card = page.visible("plotCard")
    assert card.contains(result.item())
    for path in (
        "side.exportButton",
        "side.showButton",
        "side.openInRunsButton",
        "plotCard.copyDetailsButton",
    ):
        name = path.split(".")[1]
        found = page.present(path)
        if not found:
            assert name == "copyDetailsButton" and state != "failed"
            continue
        button = page.visible(path)
        assert button.property("implicitWidth") <= button.width() + 2, name
        assert result.contains(button.item()), name
    if state == "failed":
        block = page.visible("plotCard.detailsBlock").rect_in(body)
        assert block.left() >= -1 and block.right() <= body.width() + 1
    plot = page.visible("plotCard.runPlot")
    assert plot.property("height") > 0
    params = page.visible("paramsCard").rect_in(body)
    assert params.right() <= card.rect_in(body).left() + 1
    for path in ("header.startButton", "header.stateTag"):
        assert page.visible(path).property("visible"), path
    screen.focus_on(page.visible("details.notesField.field"))
    screen.shown.settle()
    notes = page.visible("details.notesField.field").rect_in(body)
    assert notes.top() >= -1 and notes.bottom() <= body.height() + 1
    inside_window(screen)


def test_a_fact_time_is_shown_as_a_clock_and_a_new_code_as_it_is(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "failed")
    screen = page.screen
    screen.click(page.visible("plotCard.detailsButton"))
    block = page.visible("plotCard.factList")
    block.setProperty("visible", True)
    card = page.visible("plotCard")
    card.setProperty(
        "detailFacts",
        [
            {"code": "time", "value": "2026-11-29T14:03:17+00:00"},
            {"code": "odd_code", "value": "x"},
        ],
    )

    def names() -> list[str]:
        return page.fact_texts("factName")

    # `items` sorts by place on screen: until the column has laid its rows out they share one
    # place and come back in the walk's order, so wait for the layout, not for two event turns
    screen.shown.wait_until(
        lambda: names() == ["Time", "odd_code"], "the facts laid out in order"
    )
    values = page.fact_texts("factValue")
    assert re.fullmatch(r"\d\d:\d\d:\d\d", values[0]), values
    assert values[1] == "x"


@pytest.mark.parametrize(
    ("code", "line"),
    [
        ("en", "outputs at zero · gate not kept on, brought to zero · 47 points saved"),
        (
            "it",
            "uscite a zero · canale gate non lasciato acceso, portato a zero · 47\u00a0punti salvati",
        ),
    ],
)
def test_a_failed_run_says_the_kept_channel_it_brought_to_zero(
    experiments_screen: Make, code: str, line: str
) -> None:
    page = open_run(experiments_screen, "failed")
    screen = page.screen
    act(screen.shown.bridges.language, "setLanguage", code=code)
    control = screen.seams.controls[-1]
    view = replace(control.scene.view, keep_zeroed=("gate",))
    control.scene = replace(control.scene, view=view)
    control.on_change()
    screen.shown.wait_until(lambda: page.run.result.get("keepZeroed") == ["gate"], "it")
    screen.shown.wait_until(lambda: detail(page) == line, f"the line in {code}")


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize(
    ("code", "line"),
    [
        ("en", "outputs at zero · gate not kept on, brought to zero · 47 points saved"),
        (
            "it",
            "uscite a zero · canale gate non lasciato acceso, portato a zero · 47\u00a0punti salvati",
        ),
    ],
)
def test_the_result_line_wraps_the_kept_and_zeroed_part_instead_of_cutting_it(
    experiments_screen: Make, code: str, line: str, size: tuple[int, int]
) -> None:
    page = open_run(experiments_screen, "failed", size=size)
    screen = page.screen
    act(screen.shown.bridges.language, "setLanguage", code=code)
    control = screen.seams.controls[-1]
    view = replace(control.scene.view, keep_zeroed=("gate",))
    control.scene = replace(control.scene, view=view)
    control.on_change()
    screen.shown.wait_until(lambda: detail(page) == line, f"the line in {code}")
    inside_window(screen)
    label = page.visible("plotCard.runResult.detailLabel")
    assert not label.property("truncated"), label.property("text")
    # all of it is laid out: the label is as tall as its text, and sits in the result line
    assert label.height() + 1 >= label.property("contentHeight"), size
    assert label.property("contentWidth") <= label.width() + 1, size
    assert page.visible("plotCard.runResult").contains(label.item()), size
