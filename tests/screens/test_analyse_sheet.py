"""The Analyse sheet (M8 step 7a): the list of analyses that fit the chosen runs, by real QML and QTest
events. The plugins are folders of manifest blocks (nothing starts a worker); the runs are `run.json` only."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Q_ARG, QMetaObject, Qt

from nanoapp.bridges import analyses as analyses_module
from core_support import analyses as support
from tests.harness.runs import Make, RunsScreen
from tests.runs_support import quick_run, stamp
from tests.screens.test_runs_screen_scope_and_moves import (
    SHIFT,
    choose,
    click_row,
    open_menu,
)
from tests.bridges_support import act

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.runs",
    "tests.runs_support",
)

FIT = {"vg": "V", "i": "A"}
SCENARIOS = "scenarios"


def world(project: Path) -> None:
    for n in range(3):
        quick_run(
            project / f"r{n}",
            started=stamp(n * 5),
            name=f"S{n + 1}",
            entry="a:exp",
        )


@pytest.fixture
def install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """`install(plugin=[blocks], ...)`: plugins the Analyses bridge looks in."""

    def make(**plugins: list[dict]) -> None:
        for name, blocks in plugins.items():
            support.plugin_of(tmp_path, name, blocks)
        monkeypatch.setattr(
            analyses_module, "_folders", lambda context: [tmp_path / "plugins"]
        )

    return make


def analysis(ref: str, name: str, columns: dict | None = None, **fields: Any) -> dict:
    return support.analysis_block(ref, name, columns or FIT, **fields)


def sheet(screen: RunsScreen) -> Any:
    return screen.handle("analyseSheet")


def gone(screen: RunsScreen, path: str = "analyseSheet") -> None:
    screen.wait(lambda: not screen.handle(path).property("visible"), f"{path} gone")


def rows(screen: RunsScreen, kind: str) -> list[Any]:
    """The rows of `kind` the list draws now (a row holds its content, which knows its kind)."""
    found = screen.handle("analyseSheet.rows").all()
    return [
        r for r in found if r.shown() and r.part("content").property("kind") == kind
    ]


def plain(value: Any) -> Any:
    return value.toVariant() if hasattr(value, "toVariant") else value


def entries(screen: RunsScreen) -> list[dict]:
    return plain(sheet(screen).property("entries"))


def kinds(screen: RunsScreen) -> list[str]:
    return [e["kind"] for e in entries(screen)]


def labels(screen: RunsScreen) -> list[str]:
    """The text of each entry: a heading's, an analysis' name, 'fold:<plugin>' or 'lack'."""
    return [
        e.get("text") or e["item"]["name"]
        if e["kind"] in ("heading", "item", "lacking")
        else e["kind"] + (":" + e["plugin"] if e["kind"] == "fold" else "")
        for e in entries(screen)
    ]


def ask(screen: RunsScreen, count: int = 1) -> None:
    """Select `count` rows (the newest first) and press Shift A on the list."""
    click_row(screen, 0)
    for _ in range(count - 1):
        screen.key(Qt.Key.Key_Down, SHIFT)
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus on the list")
    screen.key(Qt.Key.Key_A, SHIFT)
    screen.open_at("analyseSheet")


def current(screen: RunsScreen) -> str:
    entry = entries(screen)[sheet(screen).property("current")]
    return entry["item"]["name"] if entry["kind"] == "item" else entry["kind"]


def test_shift_a_opens_the_sheet_on_the_selected_runs_with_the_search_field_focused(
    runs_screen: Make, install: Callable[..., None]
) -> None:
    install(
        **{
            SCENARIOS: [
                support.experiment_block("a:exp", "Scenario", analyses=("beta",)),
                analysis("a:alpha", "Alpha"),
                analysis("a:beta", "Beta"),
            ]
        }
    )
    screen = runs_screen(world)
    ask(screen, 2)
    assert list(plain(sheet(screen).property("runIds"))) == [
        row["folder"] for row in screen.rows()[:2]
    ]
    assert screen.focus_name() == "analyseSearchInput"
    # suggested first, then the rest under the plugin's name
    assert labels(screen) == ["Suggested", "Beta", SCENARIOS, "Alpha"]
    assert current(screen) == "Beta"
    screen.key(Qt.Key.Key_Down)
    assert current(screen) == "Alpha"  # the heading is skipped
    screen.key(Qt.Key.Key_Down)
    assert current(screen) == "Alpha"  # and the end stops
    screen.key(Qt.Key.Key_Up, None)
    screen.key(Qt.Key.Key_Up, None)
    assert current(screen) == "Beta"
    screen.key(Qt.Key.Key_Escape)
    gone(screen)
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus is back")


def test_typing_filters_by_the_start_of_a_word_of_the_name_or_the_plugin(
    runs_screen: Make, install: Callable[..., None]
) -> None:
    install(
        mobility=[
            analysis("a:mu", {"en": "Field-effect mobility", "it": "Mobilità"}),
        ],
        other=[
            analysis("a:vth", "Threshold voltage"),
            analysis("a:gm", "Transconductance"),
        ],
    )
    screen = runs_screen(world)
    ask(screen)
    assert labels(screen) == [
        "mobility",
        "Field-effect mobility",
        "other",
        "Threshold voltage",
        "Transconductance",
    ]
    screen.shown.type("mob")
    assert labels(screen) == ["mobility", "Field-effect mobility"]
    assert current(screen) == "Field-effect mobility"
    screen.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    screen.key(Qt.Key.Key_Backspace)
    screen.shown.type("tr")
    assert labels(screen) == ["other", "Transconductance"]
    screen.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    screen.shown.type("oth")  # the plugin's name finds all of its analyses
    assert labels(screen)[1:] == ["Threshold voltage", "Transconductance"]
    screen.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    screen.shown.type("zzz")
    assert entries(screen) == []
    empty = screen.handle("analyseSheet.emptyLine")
    screen.wait(lambda: empty.property("visible"), "the empty line")
    assert "zzz" in empty.property("text")


def test_a_plugin_past_seven_folds_and_enter_on_the_fold_shows_the_rest(
    runs_screen: Make, install: Callable[..., None]
) -> None:
    install(
        big=[analysis(f"a:n{n}", f"Analysis {n}") for n in range(9)],
    )
    screen = runs_screen(world)
    ask(screen)
    assert kinds(screen) == ["heading"] + ["item"] * 7 + ["fold"]
    for _ in range(7):
        screen.key(Qt.Key.Key_Down)
    assert current(screen) == "fold"
    screen.key(Qt.Key.Key_Return)
    assert kinds(screen) == ["heading"] + ["item"] * 9
    # a typed query shows every match, folded or not
    screen.shown.type("analysis 8")
    assert labels(screen)[1:] == ["Analysis 8"]


def test_the_muted_line_counts_the_analyses_that_need_what_the_runs_lack_and_expands(
    runs_screen: Make, install: Callable[..., None]
) -> None:
    install(
        a=[
            analysis("a:fit", "Fits"),
            analysis("a:power", "Power", {"p": "W"}),
            analysis("a:ohm", "Resistance", {"vg": "V", "r": "ohm"}),
            analysis("a:pair", "Pair", min=2),
        ]
    )
    screen = runs_screen(world)
    ask(screen)
    assert kinds(screen) == ["heading", "item", "lack"]
    assert entries(screen)[2]["count"] == 3
    assert len(rows(screen, "lack")) == 1
    for _ in range(2):
        screen.key(Qt.Key.Key_Down)
    assert current(screen) == "lack"
    screen.key(Qt.Key.Key_Return)
    assert labels(screen)[-3:] == ["Pair", "Power", "Resistance"]
    screen.wait(lambda: len(rows(screen, "lacking")) == 3, "the unfit ones")
    screen.key(Qt.Key.Key_Return)  # again: folds
    assert kinds(screen) == ["heading", "item", "lack"]
    # two runs: the one that needs a pair fits now
    screen.key(Qt.Key.Key_Escape)
    gone(screen)
    ask(screen, 2)
    assert "Pair" in labels(screen) and entries(screen)[-1]["count"] == 2


def test_the_row_menu_offers_analyse_and_an_open_run_asks_it_by_key_and_button(
    runs_screen: Make, install: Callable[..., None]
) -> None:
    install(a=[analysis("a:fit", "Fits")])
    screen = runs_screen(world)
    click_row(screen, 1)
    open_menu(screen)
    choose(screen, "analyse")
    screen.open_at("analyseSheet")
    assert list(plain(sheet(screen).property("runIds"))) == [screen.rows()[1]["folder"]]
    screen.key(Qt.Key.Key_Escape)
    gone(screen)
    screen.open_run("r2")
    screen.key(Qt.Key.Key_A, SHIFT)
    screen.open_at("analyseSheet")
    assert list(plain(sheet(screen).property("runIds"))) == [str(screen.project / "r2")]
    screen.key(Qt.Key.Key_Escape)
    gone(screen)
    screen.shown.click_at(screen.visible("view.analyseButton"))
    screen.open_at("analyseSheet")


def test_with_three_hundred_analyses_installed_the_sheet_opens_in_under_200_ms(
    runs_screen: Make, install: Callable[..., None]
) -> None:
    install(
        **{
            f"plugin{p:02d}": [
                analysis(f"a:n{n}", f"Analysis {p:02d}-{n:02d}") for n in range(10)
            ]
            for p in range(30)
        }
    )
    screen = runs_screen(world)
    click_row(screen, 0)
    folders = [screen.rows()[0]["folder"]]
    asked = 0.0
    for _ in range(3):  # the plugins' manifests are read once, then kept
        # CPU time, not wall time: the bound is the work's cost, and a busy machine that
        # deschedules the process must not count as the work being slow.
        started = time.process_time()
        QMetaObject.invokeMethod(
            sheet(screen).item(), "ask", Q_ARG("QVariant", folders)
        )
        asked = time.process_time() - started
        screen.shown.settle()
        screen.key(Qt.Key.Key_Escape)
        gone(screen)
    assert asked < 0.2, f"the sheet took {asked:.3f} s"
    ask(screen)
    assert kinds(screen).count("item") == 7 * 30
    assert kinds(screen).count("fold") == 30
    screen.shown.type("analysis 07 03")
    assert [n for n in labels(screen) if n.startswith("Analysis")] == [
        "Analysis 03-07",
        "Analysis 07-03",
    ]


def test_shift_a_held_on_leaves_the_search_field_empty(
    runs_screen: Make, install: Callable[..., None]
) -> None:
    """The key that opened the sheet repeats while it is held: the repeats are not text."""
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QGuiApplication, QKeyEvent
    from PySide6.QtTest import QTest

    install(**{SCENARIOS: [analysis("a:alpha", "Alpha")]})
    screen = runs_screen(world)
    click_row(screen, 0)
    screen.wait(lambda: screen.focus_name() == "runTable", "the focus on list")
    window = screen.shown.window
    QTest.sendKeyEvent(QTest.KeyAction.Press, window, Qt.Key.Key_A, "A", SHIFT)
    screen.open_at("analyseSheet")
    screen.wait(lambda: screen.focus_name() == "analyseSearchInput", "the search field")
    for _ in range(3):
        QGuiApplication.sendEvent(
            window, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_A, SHIFT, "A", True)
        )
    QTest.sendKeyEvent(QTest.KeyAction.Release, window, Qt.Key.Key_A, "A", SHIFT)
    screen.shown.settle()
    assert screen.visible("analyseSheet.search.field").property("text") == ""
    screen.shown.type("fit")  # a key pressed afresh is text
    assert screen.visible("analyseSheet.search.field").property("text") == "fit"


def test_shift_a_opens_the_sheet_with_an_empty_search_field(
    runs_screen: Make, install: Callable[..., None]
) -> None:
    install(**{SCENARIOS: [analysis("a:alpha", "Alpha")]})
    screen = runs_screen(world)
    ask(screen)
    assert screen.focus_name() == "analyseSearchInput"
    assert screen.visible("analyseSheet.search.field").property("text") == ""
    assert sheet(screen).property("query") == ""


def test_the_open_sheet_rewords_the_analyses_at_once_when_the_language_changes(
    runs_screen: Make, install: Callable[..., None]
) -> None:
    install(
        lab=[
            analysis("a:mu", {"en": "Mobility", "it": "Mobilità"}),
            analysis("a:vth", {"en": "Threshold", "it": "Soglia"}),
        ]
    )
    screen = runs_screen(world)
    language = screen.shown.bridges.language
    assert act(language, "setLanguage", code="en")["ok"]
    ask(screen)
    assert labels(screen) == ["lab", "Mobility", "Threshold"]
    for code, names in (
        ("it", ["Mobilità", "Soglia"]),
        ("en", ["Mobility", "Threshold"]),
    ):
        assert act(language, "setLanguage", code=code)["ok"]
        screen.wait(lambda: labels(screen) == ["lab", *names], f"{names} shown at once")
        assert sheet(screen).property("opened")
