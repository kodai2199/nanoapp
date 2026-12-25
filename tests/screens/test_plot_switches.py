"""The plot view's switches (M9.2, C3): "Last points" and its number, "Fit to data", the note under the
plot, and what `start` sets. They change only the view (P3): the declaration is left as it is."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from nanoapp_core.plotmodel import plot_spec
from PySide6.QtCore import QMetaObject
from tests.screens.test_controls import QML_DIR
from tests.screens.test_plots_layout_and_keys import CARD, language, named

from nanoapp.plot import BuiltPlot

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

UNITS = {"vg": "V", "ids": "A"}


def rows(count: int) -> list[dict[str, float]]:
    return [{"vg": float(k), "ids": float(k)} for k in range(count)]


def card(show_window: Callable[..., Any], owner: Any, plot: dict, count: int) -> Any:
    """A `RunPlotCard` showing one declared plot with `count` points; `.built` feeds it more."""
    spec = plot_spec({"x": "vg", "y": "ids", **plot})
    built = BuiltPlot(spec, {}, UNITS, "en", owner)  # type: ignore[arg-type]
    built.append_rows(rows(count))
    built.flush()
    url = (QML_DIR / "Screens" / "RunPlotCard.qml").as_uri()
    shown = show_window(CARD.format(url=url, width=900), width=940, height=700)
    shown.window.setProperty("plots", [built.entry()])
    shown.settle()
    shown.built = built
    return shown


def item(shown: Any, name: str) -> Any:
    found = named(shown.window.contentItem(), name)
    return found[0] if found else None


def visible(shown: Any, name: str) -> bool:
    found = item(shown, name)
    return found is not None and found.isVisible()


def feed_of(shown: Any) -> Any:
    return shown.built.entry()["feed"]


def click(shown: Any, name: str) -> None:
    shown.click(item(shown, name))
    shown.settle()
    shown.built.flush()  # the feeds draw on a timer of their own
    shown.settle()


def more(shown: Any, first: int, last: int) -> None:
    shown.built.append_rows(rows(last)[first:])
    shown.built.flush()
    shown.settle()


def test_last_points_only_where_declared(
    qapp: Any, show_window: Callable[..., Any]
) -> None:
    plain = card(show_window, qapp, {}, 5)
    assert not visible(plain, "lastSwitch") and not visible(plain, "lastField")
    assert visible(plain, "logSwitch")
    declared = card(show_window, qapp, {"last": 3}, 5)
    assert visible(declared, "lastSwitch") and visible(declared, "lastField")
    assert item(declared, "lastSwitch").property("checked") is False  # off at the start
    assert item(declared, "lastField").property("text") == "3"
    assert declared.warnings == []


def test_last_points_slides(qapp: Any, show_window: Callable[..., Any]) -> None:
    shown = card(show_window, qapp, {"last": 3}, 10)
    feed = feed_of(shown)
    assert feed.xRange[0] <= 0 and feed.xRange[1] >= 9
    click(shown, "lastSwitch")
    assert feed.last is True and feed.xRange[0] > 5 and feed.xRange[1] >= 9
    assert feed.drawn <= 3
    more(shown, 10, 14)  # the window goes along with the new points
    assert feed.xRange[0] > 9 and feed.xRange[1] >= 13 and feed.drawn <= 3
    click(shown, "lastSwitch")
    assert feed.xRange[0] <= 0 and feed.xRange[1] >= 13 and feed.drawn == 14
    assert shown.built.curves.options.last == 3  # the declaration is as it was
    assert shown.warnings == []


def test_the_number_of_last_points_is_the_views_to_change(
    qapp: Any, show_window: Callable[..., Any]
) -> None:
    shown = card(show_window, qapp, {"last": 3, "start": {"last": True}}, 10)
    feed = feed_of(shown)
    field = item(shown, "lastField")
    field.setProperty("text", "6")
    QMetaObject.invokeMethod(field, "apply")  # what Enter, and leaving the field, do
    shown.built.flush()
    shown.settle()
    assert feed.lastN == 6 and feed.drawn == 6 and shown.built.curves.options.last == 3
    for typed in ("2,5", "10 000", "4 V", "1", ""):
        item(shown, "lastField").setProperty("text", typed)
        QMetaObject.invokeMethod(item(shown, "lastField"), "apply")
        assert feed.lastN == 6, typed
        assert item(shown, "lastField").property("text") == "6", typed


def test_fit_to_data_and_back(qapp: Any, show_window: Callable[..., Any]) -> None:
    held = {"x_range": [0, 10], "y_range": [0, 2]}
    assert not visible(card(show_window, qapp, {}, 5), "fitSwitch")
    shown = card(show_window, qapp, held, 13)
    feed = feed_of(shown)
    assert visible(shown, "fitSwitch")
    assert item(shown, "fitSwitch").property("checked") is False  # the range holds
    assert feed.xRange == [0, 10]
    click(shown, "fitSwitch")
    assert feed.fit is True and feed.xRange == [0, 12]
    assert visible(shown, "fitSwitch")  # it stays, to give the range back
    click(shown, "fitSwitch")
    assert feed.fit is False and feed.xRange == [0, 10]
    assert shown.warnings == []


def test_outside_note_counts(qapp: Any, show_window: Callable[..., Any]) -> None:
    held = {"x_range": [0, 10], "y_range": [0, 20]}
    shown = card(show_window, qapp, held, 13)  # x 11 and 12: two points outside
    assert visible(shown, "outsideNote")
    assert item(shown, "outsideNote").property("text") == "2 points outside the range"
    more(shown, 13, 14)
    assert item(shown, "outsideNote").property("text") == "3 points outside the range"
    click(shown, "fitSwitch")
    assert not visible(shown, "outsideNote")  # fitted: nothing is outside
    assert not visible(card(show_window, qapp, {}, 13), "outsideNote")
    with language("it"):  # the plural forms follow the language
        one = card(show_window, qapp, held, 12)
        assert (
            item(one, "outsideNote").property("text")
            == "1\u00a0punto fuori dall'intervallo"
        )
        more(one, 12, 14)
        assert (
            item(one, "outsideNote").property("text")
            == "3\u00a0punti fuori dall'intervallo"
        )


def test_start_switches(qapp: Any, show_window: Callable[..., Any]) -> None:
    start = {"log_y": True, "last": True, "fit": True}
    plot = {"last": 3, "x_range": [0, 5], "start": start}
    shown = card(show_window, qapp, plot, 10)
    feed = feed_of(shown)
    for name in ("logSwitch", "lastSwitch", "fitSwitch"):
        assert item(shown, name).property("checked") is True, name
    assert feed.logY and feed.last and feed.fit and feed.drawn <= 3
    # a switch a start key leaves out is as the declaration says
    plain = card(show_window, qapp, {"last": 3, "x_range": [0, 5]}, 10)
    for name in ("logSwitch", "lastSwitch", "fitSwitch"):
        assert item(plain, name).property("checked") is False, name
    free = card(
        show_window, qapp, {"start": {"log_x": True}}, 5
    )  # a start key may turn log x on
    assert item(free, "logXSwitch").property("checked") is True
    never = card(show_window, qapp, {"start": {"log_x": False}}, 5)
    assert not visible(never, "logXSwitch")  # off at start is not a declared log x
    off = card(show_window, qapp, {"log_y": True, "start": {"log_y": False}}, 5)
    assert item(off, "logSwitch").property("checked") is False
    declared = card(show_window, qapp, {"log_x": True, "start": {"log_x": False}}, 5)
    assert visible(declared, "logXSwitch")  # declared log x: offered, off at the start
    assert item(declared, "logXSwitch").property("checked") is False
    assert feed_of(declared).logX is False
    click(declared, "logXSwitch")
    assert feed_of(declared).logX is True


def test_every_switch_stays_inside_the_card_at_every_width(
    qapp: Any, show_window: Callable[..., Any]
) -> None:
    shown = card(show_window, qapp, {"last": 300, "x_range": [0, 5]}, 5)
    card_item = named(shown.window.contentItem(), "runPlotCard")[0]
    for width in range(400, 700, 7):
        card_item.setWidth(width)
        for _ in range(2):  # a layout is polished on the next frame
            shown.settle()
            shown.window.grabWindow()
        edge = card_item.mapRectToScene(card_item.boundingRect()).right()
        for name in ("logSwitch", "lastSwitch", "lastField", "fitSwitch"):
            box = item(shown, name)
            assert box.mapRectToScene(box.boundingRect()).right() <= edge - 12, (
                width,
                name,
            )
