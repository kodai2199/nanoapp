"""A small window keeps what it shows readable: the Runs table and the hints of the status line.

At 960x600 (the smallest window) and at a roomy one, in English and in Italian: a duration is never cut,
the name column keeps a useful part of every name (and the names of one sample stay apart), and a hint of
the bottom line is shown whole or not at all, on every screen the picture tool knows.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetricsF
from PySide6.QtQml import QQmlEngine, QQmlExpression

from nanoapp import _bench_fake as bench_fake
from nanoapp import shots
from tests.bench_screen_support import Make as BenchMake
from tests.bench_screen_support import ready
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


# --- the review's data: rows that must stay apart, numbers that must stay whole -------------------

STRESS_SIZES = [(960, 600), (1120, 700), (1280, 800), (1920, 1080)]
LONG_PROJECT = "Graphene field-effect transistors, batch B 2026"
SHORT_PROJECT = "Graphene FETs"
THRESHOLD = {"en": "Threshold voltage", "it": "Tensione di soglia"}
HEADS = {
    "en": {"project": "Project", "points": "Points"},
    "it": {"project": "Progetto", "points": "Punti"},
}
STANDARD_GAP = 8  # Theme.space2


def _edit(folder: Path, **changes: Any) -> None:
    record = json.loads((folder / "run.json").read_text())
    record.update(changes)
    (folder / "run.json").write_text(json.dumps(record))


def _analysis(folder: Path, runs: int, **fields: Any) -> None:
    quick_run(folder, sample="chip 4", **fields)
    record = json.loads((folder / "run.json").read_text())
    record["made_by"] = {**record["made_by"], "kind": "analysis", "name": THRESHOLD}
    record["name_parts"] = {"analysis": "fet:vth", "name": THRESHOLD, "runs": runs}
    (folder / "run.json").write_text(json.dumps(record))


def stress_runs(project: Path) -> None:
    """Analysis rows told apart only by a count, names with one start, projects with one start,
    1,234,567 points, an 8-day run and a run of last year, over three projects."""
    other = project.parent
    long_home, short_home = other / LONG_PROJECT, other / SHORT_PROJECT
    chip = {
        "sample": "chip 4",
        "experiment": "Transfer curve, long sweep of the drain current",
    }
    _analysis(project / "a3", 3, started=stamp(0, day=22), ended=stamp(1, day=22))
    _analysis(project / "a12", 12, started=stamp(0, day=21), ended=stamp(1, day=21))
    quick_run(
        project / "long12",
        name="Tensione di soglia, chip lungo 12",
        started=stamp(0, day=20),
        ended=stamp(12, day=28),
        **chip,
    )
    quick_run(
        project / "long11",
        name="Tensione di soglia, chip lungo 11",
        started=stamp(0, day=19),
        ended=stamp(40, day=19),
        **chip,
    )
    quick_run(
        long_home / "long10",
        name="Tensione di soglia, chip lungo 10",
        started=stamp(0, day=18),
        ended=stamp(40, day=18),
        **chip,
    )
    quick_run(
        project / "s9",
        name="S9",
        sample="Campione di grafene esfoliato A12",
        experiment="Output curve",
        started=stamp(0, day=16),
        ended=stamp(40, day=16),
        simulated=True,
    )
    _edit(project / "s9", points=1234567)
    quick_run(
        project / "s8",
        name="S8",
        sample="c1",
        state="failed",
        error="boom",
        started=stamp(0, day=15),
        ended=stamp(4, day=15),
    )
    quick_run(
        long_home / "s7",
        name="S7",
        sample="c1",
        started=stamp(0, day=14),
        ended=stamp(40, day=14),
    )
    quick_run(
        short_home / "c1",
        name="Misura notturna del ponte di Hall con campo 0.5 T",
        sample="c2",
        started="2026-02-03T10:00:00.000+00:00",
        ended="2026-02-03T10:09:00.000+00:00",
    )
    quick_run(
        project / "y2025",
        name="Y2025",
        sample="c2",
        started="2025-12-12T11:00:00.000+00:00",
        ended="2025-12-12T11:09:00.000+00:00",
    )


def stressed(
    runs_screen: Make, size: tuple[int, int], scope: str, language: str
) -> RunsScreen:
    """The Runs section with every row drawn (a tall window: the width is what columns follow)."""
    return open_runs(runs_screen, stress_runs, (size[0], 1500), scope, language)


def texts(screen: RunsScreen, name: str) -> list[str]:
    return [str(label.property("text")) for label in drawn(screen, name)]


def shown_in(label: Any) -> str:
    """What `label` shows of its text (the label elides it, or it came already short)."""
    return QFontMetricsF(label.property("font")).elidedText(
        str(label.property("text")), Qt.TextElideMode.ElideMiddle, label.width()
    )


@pytest.mark.parametrize("language", ["en", "it"])
@pytest.mark.parametrize("scope", ["project", "all"])
@pytest.mark.parametrize("size", STRESS_SIZES)
def test_the_shown_names_and_projects_are_distinct_and_no_number_is_cut(
    runs_screen: Make, size: tuple[int, int], scope: str, language: str
) -> None:
    screen = stressed(runs_screen, size, scope, language)
    rows = screen.rows()
    names = drawn(screen, "runName")
    assert len(names) == len(rows)
    shown = [shown_in(label) for label in names]
    assert len(set(shown)) == len({row["name"] for row in rows}), shown
    heads = [
        str(head.property("text"))
        for head in items_named(screen.shown.window.contentItem(), "columnHead")
    ]
    if scope == "all":
        projects = [shown_in(label) for label in drawn(screen, "project")]
        assert len(projects) == len(rows), "Project shows in the list of all projects"
        assert len(set(projects)) == len({row["project"] for row in rows}) == 3, (
            projects
        )
        assert HEADS[language]["project"] in heads, heads
        # each project shows whole, or its first word (up to 12 letters, at least 6) whole
        for project in {row["project"] for row in rows}:
            head = project[: min(12, max(6, len(project.split()[0])))]
            assert any(s == project or s.startswith(head) for s in projects), (
                project,
                projects,
            )
    else:
        assert drawn(screen, "project") == []
    for name in ("when", "points", "duration"):
        for label in drawn(screen, name):
            assert label.property("truncated") is False, (name, label.property("text"))
    points = texts(screen, "points")
    # the points column: whole numbers with their header, or neither
    assert bool(points) == (HEADS[language]["points"] in heads), (points, heads)
    if points:
        assert "1234567" in points, points


@pytest.mark.parametrize("language", ["en", "it"])
@pytest.mark.parametrize("size", [(960, 600), (1280, 800)])
def test_a_filter_does_not_move_the_columns(
    runs_screen: Make, size: tuple[int, int], language: str
) -> None:
    screen = stressed(runs_screen, size, "all", language)
    window = screen.shown.window.contentItem()

    def columns() -> list[tuple[str, float, float]]:
        return [
            (
                str(head.property("text")),
                round(head.mapToItem(window, 0, 0).x(), 1),
                head.width(),
            )
            for head in items_named(window, "columnHead")
        ]

    before = columns()
    screen.runs.filter = "S8"
    screen.wait(lambda: len(screen.rows()) == 1, "the filter")
    screen.settle_list()
    screen.shown.window.grabWindow()
    assert drawn(screen, "runName")[0].property("text") == "S8"
    assert columns() == before


def when_gaps(screen: RunsScreen) -> list[float]:
    """The space from the end of each date to the next shown column."""
    found: list[float] = []
    for row in screen.items("runRow"):
        item = checked(row.item(), "a row")
        when = items_named(item, "when")[0]
        cells = (
            [label.parentItem() for label in items_named(item, "experiment")]
            + items_named(item, "project")
            + items_named(item, "runName")
        )
        left = min(cell.mapToItem(item, 0, 0).x() for cell in cells)
        found.append(left - when.mapToItem(item, when.width(), 0).x())
    return found


@pytest.mark.parametrize("language", ["en", "it"])
@pytest.mark.parametrize("size", STRESS_SIZES)
def test_both_scopes_show_the_date_one_way_and_a_standard_gap_follows_it(
    runs_screen: Make, size: tuple[int, int], language: str
) -> None:
    screen = stressed(runs_screen, size, "project", language)
    own, gaps = texts(screen, "when"), when_gaps(screen)
    screen.runs.scope = "all"
    screen.wait(lambda: screen.runs.scope == "all", "the scope")
    screen.settle_list()
    screen.shown.settle()
    screen.shown.window.grabWindow()
    assert set(own) <= set(texts(screen, "when")), (own, texts(screen, "when"))
    assert min(gaps + when_gaps(screen)) >= STANDARD_GAP, (gaps, when_gaps(screen))


@pytest.mark.parametrize("size", [(960, 600), (1280, 800), (1920, 1080)])
@pytest.mark.parametrize("language", ["en", "it"])
def test_the_opened_run_s_date_follows_its_name(
    runs_screen: Make, language: str, size: tuple[int, int]
) -> None:
    screen = open_runs(runs_screen, stress_runs, size, "project", language)
    screen.open_run("long12")
    screen.shown.settle()
    head, tail = screen.one("subtitleHead"), screen.one("subtitleTail")
    root = screen.shown.window.contentItem()
    # where the name's text ends, not its box: a box stretched to the date hid the gap
    left, right = (
        float(head.property("leftPadding")),
        float(head.property("rightPadding")),
    )
    room = float(head.property("width")) - left - right
    drawn = left + min(float(head.property("contentWidth")), room)
    end = checked(head.item(), "the name").mapToItem(root, drawn, 0)
    start = checked(tail.item(), "the date").mapToItem(root, 0, 0)
    assert 0 <= start.x() - end.x() <= 12, (end.x(), start.x())


@pytest.mark.parametrize("language", ["en", "it"])
def test_the_opened_run_names_its_date_whole_in_the_smallest_window(
    runs_screen: Make, language: str
) -> None:
    screen = open_runs(runs_screen, stress_runs, (960, 600), "project", language)
    screen.open_run("long12")
    screen.shown.settle()
    tail = screen.one("subtitleTail")
    assert tail.property("truncated") is False
    date = str(tail.property("text")).removeprefix("· ")
    assert str(screen.prop("runHeader", "subtitle")).endswith(date)
    window = screen.shown.window
    right = checked(tail.item(), "the date").mapToItem(
        window.contentItem(), tail.property("width"), 0
    )
    assert right.x() <= window.width(), "the date is inside the window"


@pytest.mark.parametrize("language", ["en", "it"])
@pytest.mark.parametrize("steps", [1, 5, 9])
def test_the_menu_of_a_row_opens_inside_the_smallest_window(
    runs_screen: Make, language: str, steps: int
) -> None:
    screen = open_runs(runs_screen, stress_runs, (960, 600), "all", language)
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus on the list")
    for _ in range(steps):
        screen.key(Qt.Key.Key_Down)
    screen.key(Qt.Key.Key_Menu)
    screen.wait(lambda: screen.find("runMenu").property("opened"), "the menu")
    screen.shown.settle()
    menu = screen.find("runMenu")
    top, height = menu.property("y"), menu.property("height")
    assert top >= 0, top
    assert top + height <= screen.shown.window.height(), (top, height)


def test_the_bench_hints_put_the_main_actions_first_and_movement_last(
    bench_screen: BenchMake,
) -> None:
    screen = ready(bench_screen, bench_fake.attention_view())
    found = screen.find("statusLine").property("hints").toVariant()
    labels = [hint["label"] for hint in found]
    assert labels[-1] == "move", labels
    assert labels.index("menu") < labels.index("find") < labels.index("overview"), (
        labels
    )
