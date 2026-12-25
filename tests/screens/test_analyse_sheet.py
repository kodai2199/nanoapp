"""The Analyse sheet (M8 step 7a): the list of analyses that fit the chosen runs, by real QML and QTest
events. The plugins are folders of manifest blocks (nothing starts a worker); the runs are `run.json` only."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from nanoapp_sdk.problem import Problem
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication

from nanoapp.bridges import analyses as analyses_module
from nanoapp.bridges.base import said
from core_support import analyses as support
from tests.harness.runs import Make, RunsScreen
from tests.runs_support import quick_run, stamp
from tests.screens.test_runs_screen_scope_and_moves import (
    SHIFT,
    choose,
    click_row,
    open_menu,
)

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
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


def unread(name: str, problem: Problem, again: bool) -> dict:
    """A plugin that cannot be used, as `Experiments.offers` says it."""
    return {
        "ref": f"{name}:{name}:{name}",
        "name": name,
        "plugin": name,
        "problem": said(problem),
        "again": again,
    }


def test_a_plugin_that_cannot_be_used_is_shown_with_its_way_out(
    runs_screen: Make, install: Callable[..., None]
) -> None:
    lines = "requires = 1  # [a]"
    install(lab=[analysis("a:cond", "Conductance")])
    screen = runs_screen(world)
    found = screen.shown.bridges.experiments
    # a read still out would put the real offers back over these
    screen.wait(lambda: found.listed and not found._timer.isActive(), "the offers read")
    found.assign(
        offers=[
            unread("broken", Problem("manifest", {"detail": "bad line"}), True),
            unread("old", Problem("sdk-old", {"lines": lines}), False),
            unread("later", Problem("plugin-reading", {"plugin": "later"}), False),
        ]
    )
    ask(screen)

    broken = sheet(screen).part("unusableRows").all()
    texts = [row.part("why").property("text") for row in broken]
    assert len(texts) == 3 and "bad line" in texts[0]
    assert "still being read" in texts[2]
    again = [r.part("again") for r in broken if r.part("again").shown()]
    copy = [r.part("copy") for r in broken if r.part("copy").shown()]
    assert (len(again), len(copy)) == (1, 1)
    refused: list = []
    screen.shown.bridges.experiments.refusedProblem.connect(
        lambda action, problem: refused.append(action)
    )
    QGuiApplication.clipboard().clear()
    assert all(b.width() >= b.property("implicitWidth") for b in again + copy)
    screen.shown.click(copy[0])
    assert QGuiApplication.clipboard().text() == lines
    screen.shown.click(again[0])
    assert refused == ["prepare"]  # reached the bridge, which knows no such plugin
    # and by keyboard, from the search field
    for button_ in (again[0], copy[0]):
        screen.focus_on(sheet(screen).part("search.field"))
        for _ in range(8):
            if button_.property("activeFocus"):
                break
            screen.key(Qt.Key.Key_Tab)
        assert button_.property("activeFocus")
        QGuiApplication.clipboard().clear()
        screen.key(Qt.Key.Key_Return)
    assert refused == ["prepare", "prepare"]
    assert QGuiApplication.clipboard().text() == lines


def test_the_open_sheet_follows_a_plugin_read_again(
    runs_screen: Make, install: Callable[..., None]
) -> None:
    install(lab=[analysis("a:cond", "Conductance")])
    screen = runs_screen(world)
    ask(screen)
    assert "Resistance" not in labels(screen)
    install(more=[analysis("a:res", "Resistance")])
    screen.shown.bridges.analyses.pluginsChanged.emit()
    screen.wait(lambda: "Resistance" in labels(screen), "the analysis read again")
