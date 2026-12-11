"""Several maps in one run: each its own tab of the plot card, line plots and maps alike (M6.4 step 8a)."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt

from tests.bridges_support import until
from tests.experiment_page_support import open_run
from tests.experiments_screen_support import Make

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.experiments_screen_support",
)


def feed_of(page: Any, index: int) -> Any:
    return page.run.plots[index]["feed"]


def test_the_two_maps_of_a_run_are_two_tabs_one_map_shown_at_a_time(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "map")
    screen = page.screen
    shown = screen.shown
    assert [p["kind"] for p in page.run.plots] == ["map", "map"]
    assert screen.one("plotChooser").property("currentValue") == 0
    assert screen.one("runMap").property("visible")
    assert screen.items("runPlot") == []  # items() finds the ones on show
    first = screen.one("runMap").property("accessibleTitle")
    assert first == "R against Gate and bias"
    assert screen.one("scaleChoice").property("currentValue") == "linear"
    shown.key(Qt.Key.Key_2, Qt.KeyboardModifier.AltModifier)
    until(lambda: page.run.plot == 1, what="the second map")
    shown.settle()
    assert screen.one("runMap").property("accessibleTitle") == "X against Gate and bias"
    assert screen.one("scaleChoice").property("currentValue") == "symmetric"
    assert screen.one("runMap").property("filled") == feed_of(page, 1).filled > 0
    assert page.run.plots[0]["feed"] is not feed_of(page, 1)
    shown.key(Qt.Key.Key_1, Qt.KeyboardModifier.AltModifier)
    until(lambda: page.run.plot == 0, what="the first map")
    shown.settle()
    assert screen.one("runMap").property("accessibleTitle") == first
    assert shown.warnings == []


def test_the_scale_of_one_map_is_not_the_scale_of_the_other(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "map")
    screen = page.screen
    screen.focus_on(screen.one("scaleChoice"))
    screen.shown.key(Qt.Key.Key_Right)  # Log
    until(lambda: feed_of(page, 0).scale == "log", what="log on the first map")
    screen.shown.key(Qt.Key.Key_2, Qt.KeyboardModifier.AltModifier)
    until(lambda: page.run.plot == 1, what="the second map")
    screen.shown.settle()
    assert feed_of(page, 1).scale == "symmetric"
    assert screen.one("scaleChoice").property("currentValue") == "symmetric"
    screen.shown.key(Qt.Key.Key_1, Qt.KeyboardModifier.AltModifier)
    until(lambda: page.run.plot == 0, what="the first map again")
    screen.shown.settle()
    assert screen.one("scaleChoice").property("currentValue") == "log"
    assert screen.shown.warnings == []


def test_a_map_page_shows_the_map_not_the_line_plot_switches(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "map")
    screen = page.screen
    assert screen.items("logSwitch") == []
    assert screen.items("logXSwitch") == []
