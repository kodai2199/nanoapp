"""A small window keeps what it shows readable: the Runs table and the hints of the status line.

At 960x600 (the smallest window) and at a roomy one, in English and in Italian: a duration is never cut,
the name column keeps a useful part of every name (and the names of one sample stay apart), and a hint of
the bottom line is shown whole or not at all, on every screen the picture tool knows.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetricsF
from PySide6.QtQml import QQmlEngine, QQmlExpression

from nanoapp import shots
from tests.item_walk import checked, items_named
from tests.runs_screen_support import Make, RunsScreen, write_runs
from tests.runs_support import quick_run, stamp

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.runs_screen_support",
    "tests.runs_support",
)

SIZES = [(960, 600), (1120, 700), (1400, 800)]
NAME_LEAST = 96  # px: a name column is never narrower than this (when a name is longer)
APP_VIEWS = sorted(
    name for name, view in shots.VIEWS.items() if isinstance(view, shots.AppView)
)


def long_runs(project: Path) -> None:
    """Runs of one sample, the names sharing a long beginning, and one that took more than a week."""
    for number in range(6):
        quick_run(
            project / f"r{number}",
            started=stamp(number, day=2 + number),
            ended=stamp(number, 40, day=2 + number),
            name=f"Tensione di soglia, chip lungo {number + 10}",
            experiment="Transfer curve, long sweep",
            sample="chip 4",
        )
    quick_run(
        project / "week",
        started=stamp(0, day=1),
        ended=stamp(25, 12, day=9),
        name="Tensione di soglia, chip lungo 9",
        sample="chip 4",
    )


def short_runs(project: Path) -> None:
    """Runs with short names, as most labs write them."""
    write_runs(project, 6, sample="c1")


def drawn(screen: RunsScreen, name: str) -> list[Any]:
    """The visible items called `name` in the drawn rows, top to bottom."""
    found: list[Any] = []
    for row in screen.items("runRow"):
        found += items_named(checked(row.item(), "a row"), name)
    return found


def elide_of(item: Any) -> int:
    """How `item` elides (a Text enum Python has no converter for: asked in QML)."""
    expression = QQmlExpression(QQmlEngine.contextForObject(item), item, "elide")
    return int(expression.evaluate()[0])


def open_runs(
    runs_screen: Make, prepare: Any, size: tuple[int, int], scope: str, language: str
) -> RunsScreen:
    """The Runs section of the app in a window of `size`, in `language` and `scope`, drawn."""
    screen = runs_screen(prepare)
    window = screen.shown.window
    window.resize(*size)
    screen.shown.wait_until(lambda: window.width() == size[0], "the size")
    if language != "en":
        screen.find("languageSwitch").activated.emit(language)
        screen.wait(
            lambda: screen.shown.bridges.language.language == language, language
        )
    if scope == "all":
        screen.runs.scope = "all"
        screen.wait(lambda: screen.runs.scope == "all", "the scope")
        screen.settle_list()
    screen.shown.settle()
    window.grabWindow()  # lays out what waits to be polished
    return screen


@pytest.mark.parametrize("language", ["en", "it"])
@pytest.mark.parametrize("scope", ["project", "all"])
@pytest.mark.parametrize("size", SIZES)
def test_the_runs_table_keeps_numbers_whole_and_names_apart(
    runs_screen: Make, size: tuple[int, int], scope: str, language: str
) -> None:
    screen = open_runs(runs_screen, long_runs, size, scope, language)
    durations = drawn(screen, "duration")
    assert len(durations) >= 5
    for label in durations:
        assert label.property("truncated") is False, label.property("text")
    assert any(str(label.property("text")).startswith("192:") for label in durations)
    for name in ("when", "points"):
        for label in drawn(screen, name):
            assert label.property("truncated") is False, label.property("text")
    names = drawn(screen, "runName")
    assert len(names) >= 5
    elided = {}
    for label in names:
        assert label.width() >= NAME_LEAST, (label.property("text"), label.width())
        assert elide_of(label) == Qt.TextElideMode.ElideMiddle.value
        text = str(label.property("text"))
        elided[text] = QFontMetricsF(label.property("font")).elidedText(
            text, Qt.TextElideMode.ElideMiddle, label.width()
        )
    assert len(set(elided.values())) == len(elided), elided


@pytest.mark.parametrize("names", ["long", "short"])
@pytest.mark.parametrize("language", ["en", "it"])
@pytest.mark.parametrize("scope", ["project", "all"])
@pytest.mark.parametrize("size", [(960, 600), (1120, 700)])
def test_no_header_of_the_runs_table_is_cut_and_the_experiment_keeps_its_first_word(
    runs_screen: Make, size: tuple[int, int], scope: str, language: str, names: str
) -> None:
    screen = open_runs(
        runs_screen,
        {"long": long_runs, "short": short_runs}[names],
        size,
        scope,
        language,
    )
    heads = items_named(screen.shown.window.contentItem(), "columnHead")
    assert len(heads) >= 6
    for head in heads:
        assert head.property("truncated") is False, head.property("text")
        assert head.width() >= QFontMetricsF(head.property("font")).horizontalAdvance(
            str(head.property("text"))
        ), head.property("text")
    for name in ("when", "points", "duration", "sample"):
        for label in drawn(screen, name):
            assert label.property("truncated") is False, label.property("text")
    experiments = drawn(screen, "experiment")
    assert len(experiments) >= 5
    for label in experiments:
        text = str(label.property("text"))
        elided = QFontMetricsF(label.property("font")).elidedText(
            text, Qt.TextElideMode.ElideRight, label.width()
        )
        assert elided.startswith(text.split()[0]), (text, elided, label.width())


@pytest.mark.parametrize("language", ["en", "it"])
@pytest.mark.parametrize("name", APP_VIEWS)
def test_no_hint_of_the_bottom_line_is_cut_in_the_smallest_window(
    name: str, language: str, qapp: Any, tmp_path: Path
) -> None:
    from dataclasses import replace

    view = replace(shots.VIEWS[name], width=960, height=600)
    cut: list[str] = []
    seen: list[int] = []

    def inspect(window: Any, running: Any, recorded: Any) -> None:
        hints = items_named(window.contentItem(), "statusHint")
        seen.append(len(hints))
        for hint in hints:
            for item in items_named(hint, "statusHintLabel"):
                if item.property("truncated") is not False:
                    cut.append(str(item.property("text")))

    problems: list[str] = []
    shots._draw_app(view, "light", language, tmp_path, problems, name, inspect=inspect)
    assert not problems, problems
    assert seen, "the picture was never inspected"
    assert cut == [], f"{name} {language}: hints cut: {cut}"


STATUS = """
AppStatusLine {
    objectName: "line"
    anchors.left: parent.left
    anchors.right: parent.right
    anchors.bottom: parent.bottom
    stateText: "No instruments in use"
    hints: [{ keys: ["Enter"], label: "open" }, { keys: ["F3"], label: "filter the list of runs" },
        { keys: ["A"], label: "all projects" }, { keys: ["C"], label: "compare" }, { keys: ["1", "2"], label: "sections" }]
}
"""


@pytest.mark.parametrize("width", [320, 480, 640, 960])
def test_the_bottom_line_shows_the_hints_that_fit_whole_the_most_important_first(
    show_window: Any, width: int
) -> None:
    shown = show_window(STATUS, width=width)
    shown.settle()
    shown.window.grabWindow()
    root = shown.window.contentItem()
    hints = items_named(root, "statusHint", visible=False)
    assert len(hints) == 5
    visible = [h.isVisible() for h in hints]
    # the ones shown are the first ones, with nothing missing in between
    assert visible == sorted(visible, reverse=True), visible
    assert visible[0], "the most important hint is shown"
    if width == 960:
        assert all(visible)
    else:
        assert not all(visible)
    for hint in items_named(root, "statusHintLabel"):
        assert hint.property("truncated") is False, hint.property("text")
    line = items_named(root, "line")[0]
    for hint in items_named(root, "statusHint"):
        right = hint.mapToItem(line, hint.width(), 0).x()
        assert right <= line.width(), "a hint is inside the line"
