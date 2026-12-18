"""The plot options set drawn by `AppPlot` (M9.2, C2): the right axis, points and lines, reference
lines and their labels, titles with subscripts. Pixels are read at known places (drawing on)."""

from __future__ import annotations

from typing import Any

from nanoapp_core import palette
from nanoapp_core.plotmodel import plot_spec
from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor

from nanoapp.plot import BuiltPlot
from tests.bridges.test_plot_feeds import write_run
from tests.harness.items import walk
from tests.screens.test_controls_frame import child_named
from tests.screens.test_quantity_names import rich

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
    "tests.runs_support",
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
    show_window: Any,
    owner: Any,
    plot: dict[str, Any],
    rows: list[dict[str, Any]],
    scheme: str = "light",
) -> Any:
    spec = plot_spec({"x": "vg", "y": "ids", **plot})
    assert spec is not None
    built = BuiltPlot(spec, {}, UNITS, "en", owner)
    built.append_rows(rows)
    built.flush()
    for each in built.curves.series():  # type: ignore[union-attr]
        each["feed"].flush()
    return draw(show_window, built.entry(), built, scheme)


def draw(
    show_window: Any, entry: dict[str, Any], keep: Any, scheme: str = "light"
) -> Any:
    """AppPlot showing a plot's `entry`, as the cards give it."""
    shown = show_window(PLOT, scheme=scheme, width=800, height=500)
    for name, value in (
        ("feed", entry["feed"]),
        ("curves", entry["series"]),
        ("y2Feed", entry["y2Feed"]),
        ("style", entry["style"]),
        ("refs", entry["refs"]),
    ):
        shown.window.setProperty(name, value)
    shown.keep = keep
    shown.entry = entry
    return refresh(shown)


def refresh(shown: Any) -> Any:
    """Draw what the feeds hold now (they thin on a timer of their own)."""
    shown.settle()
    for each in shown.entry["series"]:
        each["feed"].flush()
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


def near(
    shown: Any, colour: str, across: float, down: float, reach: int = 2, tol: int = 40
) -> bool:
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
        < tol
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
    # the left curve (ids = vg, blue) is far from there at 0.9 across: only the right one is level
    assert not near(shown, palette.curve_colour(0, False), 0.9, 0.5, reach=3)
    assert near(
        shown, green, 0.9, 0.5, reach=3, tol=70
    )  # a line half a pixel off is paler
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
    assert rich(label)
    assert (
        abs(label.mapToScene(QPointF(0, label.height())).y() - row) <= 3
    )  # sits on its line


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
    assert entry["title"] == "V_g and i_ds" and "titleLabels" not in entry


def decades(n: int = 5) -> list[dict[str, Any]]:
    """ids grows by a decade a point, ig sits at 1 (its log axis is flat at the bottom)."""
    return [{"vg": float(k), "ids": 10.0**k, "ig": 1.0} for k in range(n)]


def test_dark_theme_draws_the_dark_shades(show_window: Any, qapp: Any) -> None:
    shown = show(show_window, qapp, {"y2": "ig"}, line(), scheme="dark")
    assert near(shown, palette.named("green", True), 0.5, 0.5, reach=3)
    assert near(shown, palette.curve_colour(0, True), 0.125, 0.875, reach=1)


def test_runs_draws_a_saved_run_with_its_right_axis(show_window: Any, rig: Any) -> None:
    project = rig()
    points = [{"vg": 2.5 * k, "ids": 2.5 * k, "ig": 5.0} for k in range(5)]
    cols = [{"name": n, "unit": "V"} for n in ("vg", "ids", "ig")]
    plots = [{"x": "vg", "y": "ids", "y2": "ig"}]
    folder = write_run(project.project / "m", points, cols, plots)
    project.reload()
    assert project.open(folder) == []
    (entry,) = project.runs.plots
    shown = draw(show_window, entry, project)
    assert near(shown, palette.named("green"), 0.5, 0.5, reach=3)
    assert near(shown, palette.curve_colour(0, False), 0.125, 0.875, reach=1)


def test_log_axis_with_a_held_range_cuts_what_is_outside(
    show_window: Any, qapp: Any
) -> None:
    shown = show(show_window, qapp, {"y_range": [1, 100]}, decades())
    shown.keep.curves.feed.logY = True
    refresh(shown)
    blue = palette.curve_colour(0, False)
    assert (
        shown.find("plot").property("held")
        and shown.find("plot").property("outside") == 2
    )
    assert near(
        shown, blue, 0.25, 0.5, reach=3
    )  # x = 1, ids = 10: half way up 1 to 100
    assert not near(shown, blue, 0.56, -0.12, reach=3)  # the steep part above, cut off


def test_right_axis_follows_a_log_switch(show_window: Any, qapp: Any) -> None:
    rows = [{"vg": float(k), "ids": 1.0, "ig": 10.0**k} for k in range(5)]
    shown = show(show_window, qapp, {"y2": "ig"}, rows)
    shown.keep.curves.feed.logY = True
    refresh(shown)
    assert shown.keep.y2.feed.logY and shown.keep.y2.feed.yRange == [0, 4]
    assert near(shown, palette.named("green"), 0.5, 0.5, reach=3)  # x = 2, ig = 100
