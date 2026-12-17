"""The plot card of a run with legs (spec Q8): a second selector, Up · Back, beside the plot chooser;
each plot draws only the chosen leg's points; a run with no leg has no such selector."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QPointF, Qt
from PySide6.QtTest import QTest

from tests.screens.test_controls import QML_DIR
from tests.screens.test_plot_curves import curves_of, family_rows
from tests.screens.test_plots_layout_and_keys import CARD, named

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)


def entry(title: str, points: int, leg: str, legged: bool) -> dict[str, Any]:
    bundle = curves_of(["ids"])
    bundle.append_rows(family_rows([0.0], points))
    for each in bundle.series():
        each["feed"].flush()
    return {
        "title": title,
        "kind": "lines",
        "feed": bundle.feed,
        "logX": False,
        "logY": False,
        "series": bundle.series(),
        "map": {},
        "leg": leg,
        "legged": legged,
        "keep": bundle,  # the feeds live as long as the entry does
    }


def card_with(show_window: Callable[..., Any], entries: list[dict[str, Any]]) -> Any:
    url = (QML_DIR / "Screens" / "RunPlotCard.qml").as_uri()
    shown = show_window(CARD.format(url=url, width=700), width=740, height=700)
    shown.window.setProperty("plots", entries)
    shown.settle()
    shown.wait_until(
        lambda: bool(named(shown.window.contentItem(), "runPlotCard")), "the card"
    )
    shown.settle()
    return shown


def card_of(shown: Any) -> QObject:
    return named(shown.window.contentItem(), "runPlotCard")[0]


def drawn(shown: Any) -> int:
    return int(named(card_of(shown), "runPlot")[0].property("count"))


def test_a_run_without_legs_has_no_leg_selector_and_draws_every_plot(
    show_window: Callable[..., Any],
) -> None:
    shown = card_with(show_window, [entry("A", 5, "", False), entry("B", 7, "", False)])
    assert named(card_of(shown), "legChooser")[0].property("visible") is False
    assert (
        len(named(card_of(shown), "plotChooser")[0].property("model").toVariant()) == 2
    )
    assert drawn(shown) == 5


def test_before_a_point_says_its_leg_the_up_plots_are_shown_with_no_selector(
    show_window: Callable[..., Any],
) -> None:
    both = [
        entry("A", 5, "up", False),
        entry("A", 0, "back", False),
        entry("B", 6, "up", False),
        entry("B", 0, "back", False),
    ]
    shown = card_with(show_window, both)
    assert named(card_of(shown), "legChooser")[0].property("visible") is False
    titles = [
        e["text"]
        for e in named(card_of(shown), "plotChooser")[0].property("model").toVariant()
    ]
    assert titles == ["A", "B"] and drawn(shown) == 5


def test_the_leg_selector_swaps_the_points_of_every_plot_and_keeps_the_plot(
    show_window: Callable[..., Any],
) -> None:
    both = [
        entry("A", 5, "up", True),
        entry("A", 3, "back", True),
        entry("B", 9, "up", True),
        entry("B", 4, "back", True),
    ]
    shown = card_with(show_window, both)
    card = card_of(shown)
    legs = named(card, "legChooser")[0]
    assert legs.property("visible") is True
    assert [e["text"] for e in legs.property("model").toVariant()] == ["Up", "Back"]
    assert drawn(shown) == 5
    card.setProperty("currentPlot", 1)
    shown.settle()
    assert drawn(shown) == 9
    at = legs.mapToScene(QPointF(legs.width() * 0.75, legs.height() / 2)).toPoint()
    QTest.mouseClick(shown.window, Qt.MouseButton.LeftButton, pos=at)  # on "Back"
    shown.settle()
    assert card.property("leg") == "back"
    assert card.property("currentPlot") == 1  # the same plot, the other leg
    assert drawn(shown) == 4
    card.setProperty("currentPlot", 0)
    shown.settle()
    assert drawn(shown) == 3
