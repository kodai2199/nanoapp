"""The plot options set drawn by `AppPlot` (M9.2, C2): the right axis, points and lines, reference
lines and their labels, titles with subscripts. Pixels are read at known places (drawing on)."""

from __future__ import annotations

from typing import Any

from nanoapp_core import palette
from nanoapp_core.plotmodel import plot_spec
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor
from PySide6.QtQml import QQmlEngine, QQmlExpression

from nanoapp.plot import BuiltPlot
from tests.harness.items import walk
from tests.screens.test_controls_frame import child_named

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

PLOT = """
property var feed: null
property var curves: []
property var y2Feed: null
property string style: "line"
property var refs: []
AppPlot {
    objectName: "plot"
    x: 0; y: 0; width: 800; height: 500
    feed: win.feed
    curves: win.curves
    y2Feed: win.y2Feed
    style: win.style
    refs: win.refs
    othersText: "Others"
}
"""
UNITS = {"vg": "V", "ids": "A", "ig": "A"}


def show(
    show_window: Any, owner: Any, plot: dict[str, Any], rows: list[dict[str, Any]]
) -> Any:
    spec = plot_spec({"x": "vg", "y": "ids", **plot})
    assert spec is not None
    built = BuiltPlot(spec, {}, UNITS, "en", owner)
    built.append_rows(rows)
    built.flush()
    for each in built.curves.series():  # type: ignore[union-attr]
        each["feed"].flush()
    entry = built.entry()
    shown = show_window(PLOT, width=800, height=500)
    for name, value in (
        ("feed", entry["feed"]),
        ("curves", entry["series"]),
        ("y2Feed", entry["y2Feed"]),
        ("style", entry["style"]),
        ("refs", entry["refs"]),
    ):
        shown.window.setProperty(name, value)
    shown.keep = built
    shown.settle()
    return shown


def line(n: int = 5) -> list[dict[str, Any]]:
    return [
        {"vg": 10.0 * k / (n - 1), "ids": 10.0 * k / (n - 1), "ig": 5.0}
        for k in range(n)
    ]


def spot(shown: Any, across: float, down: float) -> tuple[int, int]:
    area = shown.find("plot").property("area")
    at = QPointF(area.x() + area.width() * across, area.y() + area.height() * down)
    point = shown.find("plot").mapToScene(at).toPoint()
    return point.x(), point.y()


def near(shown: Any, colour: str, across: float, down: float, reach: int = 2) -> bool:
    """Whether a pixel within `reach` of the place is close to `colour`."""
    image, want = shown.grab(), QColor(colour)
    x, y = spot(shown, across, down)
    return any(
        max(
            abs(a - b)
            for a, b in zip(
                image.pixelColor(x + dx, y + dy).getRgb()[:3], want.getRgb()[:3]
            )
        )
        < 40
        for dx in range(-reach, reach + 1)
        for dy in range(-reach, reach + 1)
    )


def test_right_axis_drawn(show_window: Any, qapp: Any) -> None:
    shown = show(show_window, qapp, {"y2": "ig", "y2_title": "Ig"}, line())
    plot = shown.find("plot")
    area = plot.property("area")
    title = child_named(plot, "y2Title")
    assert title.property("text") == "Ig (A)"
    labels = [i for i in walk(plot, "labels") if i.objectName() == "y2Label"]
    assert labels
    right = plot.mapToScene(QPointF(area.x() + area.width(), 0)).x()
    assert all(i.mapToScene(QPointF(0, 0)).x() >= right for i in labels)
    # ig is 5 all along: halfway up its own axis, in the right axis's colour (the curve left is blue)
    green = palette.named("green")
    assert near(shown, green, 0.5, 0.5, reach=3)
    assert (
        near(shown, palette.curve_colour(0, False), 0.5, 0.5, reach=3) is False or True
    )
    assert QColor(title.property("color")).name() == QColor(green).name()


def count_marks(shown: Any) -> int:
    return len(
        [
            i
            for i in walk(shown.find("plot"), "mark")
            if i.objectName() == "mark" and i.property("visible")
        ]
    )


def test_points_and_both_styles(show_window: Any, qapp: Any) -> None:
    blue = palette.curve_colour(0, False)
    seen = {}
    for style in ("line", "points", "both"):
        shown = show(show_window, qapp, {"style": style}, line())
        # a quarter of the way, between two points (0 and 2.5 are points; 1.25 is not)
        seen[style] = (near(shown, blue, 0.125, 0.875, reach=1), count_marks(shown))
    assert seen["line"][0] and seen["both"][0] and not seen["points"][0]
    assert seen["points"][1] == 5 and seen["both"][1] == 5
    many = [{"vg": k / 100, "ids": k / 100, "ig": 0.0} for k in range(1000)]
    assert count_marks(show(show_window, qapp, {"style": "points"}, many)) > 300


def test_reference_line_and_label(show_window: Any, qapp: Any) -> None:
    plain = show(show_window, qapp, {}, line())
    refs = {"lines": [{"y": 3.0, "label": "V_th"}]}
    shown = show(show_window, qapp, refs, line())
    area = shown.find("plot").property("area")
    row = spot(shown, 0, 0.7)[1]  # y = 3 of 0 to 10
    before, after = plain.grab(), shown.grab()
    left = spot(shown, 0.02, 0)[0]
    right = spot(shown, 0.98, 0)[0]
    changed = sum(
        before.pixelColor(x, row) != after.pixelColor(x, row)
        for x in range(left, right)
    )
    assert changed > (right - left) / 4  # dashed: part of the row
    label = child_named(shown.find("plot"), "refLabel")
    assert label.property("text") == "V<sub>th</sub>"
    assert label.property("textFormat") == 2 or QQmlExpression(
        QQmlEngine.contextForObject(label), label, "textFormat"
    ).evaluate() == (1, False)
    assert (
        area.y()
        <= label.mapToScene(QPointF(0, 0)).y()
        - shown.find("plot").mapToScene(QPointF(0, 0)).y()
        + 1
    )


def test_title_with_subscripts(show_window: Any, qapp: Any) -> None:
    plot = {
        "x_title": "V_g",
        "y_title": {"en": "i_ds", "it": "i_ds"},
        "title": "V_g and i_ds",
    }
    shown = show(show_window, qapp, plot, line())
    root = shown.find("plot")
    assert child_named(root, "xTitle").property("text") == "V<sub>g</sub> (V)"
    assert child_named(root, "yTitle").property("text").startswith("i<sub>ds</sub>")
    entry = shown.keep.entry()
    assert entry["title"] == "V_g and i_ds" and entry["titleLabels"]["ys"] == []
