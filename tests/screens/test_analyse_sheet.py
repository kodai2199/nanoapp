"""The Analyse sheet (M8 step 7a): the list of analyses that fit the chosen runs, by real QML and QTest
events. The plugins are folders of manifest blocks (nothing starts a worker); the runs are `run.json` only."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt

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
