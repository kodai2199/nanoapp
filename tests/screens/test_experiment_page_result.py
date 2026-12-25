"""The page of an experiment after a run (M6 step 9, part C, second half): the result line,
its actions, a run that is not safe, what a run shows on the other sections, one real run by keys,
geometry. States of the fake (`tools.fakes.run`): `done stopped failed notsafe lost awake nosave`
and, for the other sections, `running paused stopping`. Italian is not asserted (part F)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt

from tools.fakes import run as run_fake
from nanoapp.bridges import run as run_module
from nanoapp.bridges.runs import bridge as runs_bridge
from tests.bridges_support import until
from tests.harness.page import go, open_run, PageScreen, press
from tests.harness.experiments import Make
from tests.screens.test_experiment_page import inside_window, type_over

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)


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

    monkeypatch.setattr(runs_bridge, "_write_export", write)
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


def test_a_failure_has_details_and_copy_details(
    experiments_screen: Make, seen: dict[str, list[Any]]
) -> None:
    page = open_run(experiments_screen, "failed")
    assert page.present("plotCard.detailsBlock") == []
    press(page, "plotCard.detailsButton")
    block = page.visible("plotCard.detailsBlock")
    assert block.property("visible")
    assert "ZeroDivisionError" in page.run.view["errorDetail"]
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
        "fet_sweeps.py",
        "12",
    ]
    assert page.present("plotCard.detailsText") == []
    press(page, "plotCard.copyDetailsButton")
    until(lambda: len(seen["copy"]) == 1, what="the details on the clipboard")
    assert run_fake.RAISED in seen["copy"][0] and "ZeroDivisionError" in seen["copy"][0]
    press(page, "plotCard.detailsButton")
    assert page.present("plotCard.detailsBlock") == []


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
    until(lambda: page.run.view["exporting"] is True, what="the exports going")
    page.screen.shown.settle()
    assert detail(page).endswith("Exporting…")
    assert "saved as" not in detail(page)
    show(exporting=False)
    until(lambda: page.run.view["exporting"] is False, what="the exports done")
    page.screen.shown.settle()
    assert detail(page).endswith("saved as CSV and PNG")
    assert "Exporting" not in detail(page)


def test_the_awake_warning_is_said_quietly_on_the_page_and_in_the_status_line(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "awake")
    sentence = page.run.view["awake"]
    assert sentence.startswith("The PC could not be kept awake")
    assert page.texts_at("awakeLine") == [sentence]
    assert page.visible("shell.statusLine.awakeLabel").property("text") == sentence
    assert (
        page.says("header.stateTag") == "Running"
    )  # a warning, not a state of the run


# 2. the actions


def starts(page: PageScreen) -> list[Any]:
    return [c[1] for c in page.calls if c[0] == "start"]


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


@pytest.mark.parametrize("state", ["done", "stopped", "failed"])
def test_the_actions_are_beside_the_result_in_every_outcome(
    experiments_screen: Make, state: str
) -> None:
    page = open_run(experiments_screen, state)
    words = {
        "exportButton": "Export as…",
        "showButton": "Show in the file manager",
    }
    for name, text in words.items():
        assert page.visible(f"side.{name}").property("text") == text, name
    result = page.visible("plotCard.runResult")
    for name in words:
        assert result.contains(page.visible(f"side.{name}").item()), name
    # Open in Runs and Start again are the header's, beside the tag
    assert page.visible("header.openInRunsButton").property("text") == "Open in Runs"
    assert page.visible("header.startButton").property("text") == "Start again"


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
    assert not page.run.view["busy"]
    press(page, "side.exportButton")
    screen.shown.wait_until(
        lambda: page.handle("dialogs.exportMenu").property("opened"), "the menu"
    )
    screen.shown.park_pointer()
    # the menu may open under the pointer that clicked the button (the window's last
    # rows): hover then picks that row, so start the keys from the first one
    screen.shown.key(Qt.Key.Key_Home)
    for key in downs:
        screen.shown.key(key)
    screen.shown.key(Qt.Key.Key_Return)
    until(lambda: seen["export"] == [kind], what=f"the {kind} export {seen}", timeout=5)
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
    screen.shown.park_pointer()
    screen.shown.key(Qt.Key.Key_Home)  # a resting pointer may have hovered another row
    screen.shown.key(Qt.Key.Key_Return)
    until(lambda: len(seen["export"]) == 1, what="the export")
    until(lambda: page.present("plotCard.exportNoteShow") != [], what="the Show action")
    press(page, "plotCard.exportNoteShow")
    until(lambda: seen["show"] == [run_fake.FOLDER], what="the folder shown")


def test_show_in_the_file_manager_reaches_the_bridge(
    experiments_screen: Make, seen: dict[str, list[Any]]
) -> None:
    page = open_run(experiments_screen, "done")
    press(page, "side.showButton")
    until(lambda: seen["show"] == [run_fake.FOLDER], what="the folder shown")


# 3. a run that is not safe


def test_the_banner_action_brings_the_outputs_to_zero_from_the_page(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "notsafe")
    screen = page.screen
    before = len([c for c in screen.fake.live.calls if c[0] == "zero"])
    screen.click(page.visible("shell.notSafeBanner.actionButton"))
    until(
        lambda: len([c for c in screen.fake.live.calls if c[0] == "zero"]) > before,
        what="Instruments.zero",
    )


def test_start_is_off_with_its_reason_while_the_instruments_are_not_safe(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "notsafe")
    assert not page.visible("header.startButton").property("enabled")
    # C23: the reason is the Connections tag's, red, with its way out beside it
    tag = page.visible("form.connections.readyTag")
    assert tag.property("tone") == "danger"
    assert tag.property("text") == "NOT safe: gate may still be live"
    assert (
        page.visible("form.connections.reasonButton").property("text")
        == "Go to the instruments"
    )
    assert page.present("header.startLine") == []
    assert calls(page, "start") == 0 and not page.run.view["busy"]


# 4. geometry: the result line and its actions at the three sizes

SIZES = [(960, 600), (1400, 800)]


@pytest.mark.parametrize("state", ["done", "failed", "notsafe"])
@pytest.mark.parametrize("size", SIZES)
def test_an_ending_fits_the_window(
    experiments_screen: Make, state: str, size: tuple[int, int]
) -> None:
    page = open_run(experiments_screen, state, size=size)
    screen = page.screen
    if state == "failed":
        press(page, "plotCard.detailsButton")
        assert page.visible("plotCard.detailsBlock").property("visible")
    inside_window(screen)
    body = page.visible("body")
    result = page.visible("plotCard.runResult")
    card = page.visible("plotCard")
    assert card.contains(result.item())
    for path in (
        "side.exportButton",
        "side.showButton",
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
    setup = page.visible("form.setup").rect_in(body)
    assert (
        setup.bottom() <= card.rect_in(body).top() + 1
    )  # one column: the form, then the result
    runs = page.visible("header.openInRunsButton")
    assert runs.property("implicitWidth") <= runs.width() + 2
    for path in ("header.startButton", "header.stateTag"):
        assert page.visible(path).property("visible"), path
    screen.focus_on(page.visible("details.notesField.field"))
    screen.shown.settle()
    notes = page.visible("details.notesField.field").rect_in(body)
    assert notes.top() >= -1 and notes.bottom() <= body.height() + 1
    inside_window(screen)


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
    screen.shown.bridges.language.setLanguage(code)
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


def test_done_shows_the_chip_start_again_and_open_in_runs_and_start_again_starts(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "done")
    assert page.says("header.stateTag") == "Done"
    assert page.visible("header.openInRunsButton").property("text") == "Open in Runs"
    again = page.visible("header.startButton")
    assert again.property("text") == "Start again" and again.property("enabled")
    assert page.present("form.startButton") == []
    until(lambda: page.run.canStart, what="the form checked")
    page.screen.click(again)
    until(lambda: calls(page, "start") == 1, what="the start")


def test_a_double_click_on_start_again_does_not_stop_the_run_it_started(
    experiments_screen: Make, qapp: Any
) -> None:
    hints = qapp.styleHints()
    usual = hints.mouseDoubleClickInterval()
    page = open_run(experiments_screen, "done")
    calls = page.run._hub.control.called
    try:
        hints.setMouseDoubleClickInterval(60_000)  # however slow this machine is
        page.screen.click(page.visible("header.startButton"))
        until(lambda: calls("start"), what="the start")
        go(page, "running")
        page.screen.click(page.visible("header.stopButton"))
        page.screen.settle()
        assert not calls("stop")
        hints.setMouseDoubleClickInterval(1)
        until(
            lambda: (
                page.screen.click(page.visible("header.stopButton")) or calls("stop")
            ),
            what="a Stop after the double click's time",
        )
    finally:
        hints.setMouseDoubleClickInterval(usual)
