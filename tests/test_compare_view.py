"""CompareView (M8 step 7b): one card a shared plot with a curve per run, the legend, Linear and Log, the
exports and Esc, on stored runs through the real Compare bridge."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from nanoapp.bridges.compare import Compare
from PySide6.QtCore import QPointF, Qt

from tests.bridges_support import until
from tests.compare_support import compare_run, show_view
from tests.item_walk import walk
from tests.runs_support import Rig, rig, shown_folders  # noqa: F401  (fixtures)

pytest_plugins = ("tests.bridges_support",)


class View:
    """A CompareView open on two runs (or the ones a test gives)."""

    def __init__(self, shown: Any, bridge: Compare, folders: list[Path]) -> None:
        self.shown, self.bridge, self.folders = shown, bridge, folders

    def cards(self) -> list[Any]:
        """The cards, top to bottom."""
        found = [
            i
            for i in walk(self.shown.find("compareBody"), "the cards")
            if i.objectName() == "comparePlotCard"
        ]
        return sorted(found, key=lambda i: i.mapToScene(QPointF(0, 0)).y())

    def inside(self, card: Any, name: str) -> Any:
        """The item called `name` in `card`."""
        return next(i for i in walk(card, name) if i.objectName() == name)

    def legend(self, card: Any) -> list[str]:
        found = [i for i in walk(card, "legend") if i.objectName() == "legendLabel"]
        found.sort(key=lambda i: i.mapToScene(QPointF(0, 0)).y())
        return [str(i.property("text")) for i in found]

    def text(self, name: str) -> str:
        return str(self.shown.find(name).property("text"))

    def visible(self, name: str) -> bool:
        return bool(self.shown.find(name).property("visible"))


@pytest.fixture
def view(
    rig: Callable[..., Rig],  # noqa: F811
    qml_engine: Any,
    qapp: Any,
) -> Iterator[Callable[..., View]]:
    one = rig()
    made: list[tuple[Compare, Any]] = []

    def start(folders: list[Path] | None = None, **look: Any) -> View:
        chosen = folders
        if chosen is None:
            chosen = [
                compare_run(one.project / "a", "A", vds=0.1),
                compare_run(one.project / "b", "B", vds=0.5, scale=2.0),
            ]
        bridge = Compare(one.bridges.context, one.bridges.shell)
        shown = show_view(qml_engine, bridge, [str(f) for f in chosen], **look)
        made.append((bridge, shown))
        until(lambda: not bridge.loading, what="the runs")
        shown.settle()
        return View(shown, bridge, chosen)

    start.project = one.project  # type: ignore[attr-defined]
    yield start
    for bridge, shown in made:
        shown.window.close()
        shown.window.deleteLater()
        bridge.shutdown()
        bridge.release()


def test_a_card_for_each_shared_plot_and_a_crumb_with_the_run_count(view) -> None:
    one = view()
    assert len(one.cards()) == 2
    assert one.shown.warnings == []
    assert one.shown.find("compareHeader").property("crumbs").toVariant() == [
        "Runs",
        "Compare · 2 runs",
    ]
    assert not one.visible("compareLoading") and not one.visible("compareNothing")
    assert one.shown.find("compareHeader").property("subtitle") == "A, B"


def test_the_subtitle_reads_each_name_whole_when_a_name_holds_a_middle_dot(
    view,
) -> None:
    folders = [
        compare_run(view.project / "a", "Soglia · 2 misure", vds=0.1),  # type: ignore[attr-defined]
        compare_run(view.project / "b", "Soglia · S1", vds=0.5),  # type: ignore[attr-defined]
    ]
    one = view(folders)
    assert (
        one.shown.find("compareHeader").property("subtitle")
        == "Soglia · 2 misure, Soglia · S1"
    )


def test_each_card_has_the_legend_of_the_runs(view) -> None:
    one = view()
    for card in one.cards():
        assert one.legend(card) == ["vds = 0.1 V", "vds = 0.5 V"]


def test_the_log_choice_turns_the_y_axis_log_and_back(view) -> None:
    one = view()
    scale = one.inside(one.cards()[0], "compareScale")
    assert scale.property("currentValue") is False
    scale.forceActiveFocus()
    one.shown.key(Qt.Key.Key_Right)
    one.shown.settle()
    assert scale.property("currentValue") is True
    assert one.bridge._comparison.plots[0].log_y is True
    assert all(s["feed"].logY for s in one.bridge.plots[0]["series"])
    assert not any(s["feed"].logY for s in one.bridge.plots[1]["series"])
    assert one.inside(one.cards()[1], "compareScale").property("currentValue") is False
    one.shown.key(Qt.Key.Key_Left)
    one.shown.settle()
    assert scale.property("currentValue") is False
    assert one.bridge._comparison.plots[0].log_y is False


def test_the_l_key_on_the_plot_and_the_choice_agree(view) -> None:
    one = view()
    card = one.cards()[0]
    one.inside(card, "comparePlot").forceActiveFocus()
    one.shown.key(Qt.Key.Key_L)
    one.shown.settle()
    assert one.inside(card, "compareScale").property("currentValue") is True
    assert one.bridge._comparison.plots[0].log_y is True


def test_export_png_and_csv_write_into_the_first_runs_exports_and_say_so(view) -> None:
    one = view()
    exports = one.folders[0] / "exports"
    assert not one.shown.find("showFolderButton").property("enabled")
    one.shown.click(one.shown.find("exportPngButton"))
    until(lambda: (exports / "compare-vg-ig.png").is_file(), what="the PNGs")
    one.shown.wait_until(lambda: "Exported" in one.text("compareNote"), "the note")
    assert (exports / "compare-vg-i.png").is_file()
    one.shown.click(one.shown.find("exportCsvButton"))
    until(lambda: (exports / "compare.csv").is_file(), what="the CSV")
    one.shown.wait_until(
        lambda: "compare.csv" in one.text("compareNote"), "the CSV note"
    )
    assert one.shown.find("showFolderButton").property("enabled")


def test_show_folder_opens_the_exports_folder(view, shown_folders) -> None:  # noqa: F811
    one = view()
    one.shown.click(one.shown.find("exportCsvButton"))
    one.shown.wait_until(
        lambda: one.shown.find("showFolderButton").property("enabled"), "an export"
    )
    one.shown.click(one.shown.find("showFolderButton"))
    until(lambda: shown_folders, what="the folder")
    assert shown_folders == [one.folders[0] / "exports"]


def test_esc_and_the_buttons_say_back(view) -> None:
    one = view()
    window = one.shown.window
    one.shown.find("view").forceActiveFocus()
    one.shown.key(Qt.Key.Key_Escape)
    assert window.property("backs") == 1
    one.shown.click(one.shown.find("backButton"))
    assert window.property("backs") == 2
    one.shown.click(one.shown.find("compareHeaderCrumb0"))
    assert window.property("backs") == 3


def test_esc_on_a_plot_with_a_reading_only_lets_go_of_the_reading(view) -> None:
    one = view()
    plot = one.shown.find("comparePlot")
    plot.forceActiveFocus()
    one.shown.key(Qt.Key.Key_Left)  # pins a reading
    one.shown.key(Qt.Key.Key_Escape)
    assert one.shown.window.property("backs") == 0
    one.shown.key(Qt.Key.Key_Escape)
    assert one.shown.window.property("backs") == 1


def test_runs_with_no_plot_in_common_say_so_and_cannot_be_exported(view) -> None:
    a = compare_run(view.project / "x", "X", plots=(("vg", "i"),))
    b = compare_run(view.project / "y", "Y", plots=(("vg", "ig"),))
    one = view([a, b])
    assert one.cards() == []
    assert one.visible("compareNothing")
    assert not one.shown.find("exportPngButton").property("enabled")
    assert "no plot in common" in one.text("compareNote")


def test_what_the_core_left_out_shows_as_a_muted_line(view) -> None:
    one = view()
    assert not one.visible("compareNotes")
    one.bridge._comparison.notes = [
        "The plot Ig against Vg was left out: its units differ."
    ]
    one.bridge.runsChanged.emit()
    one.shown.settle()
    assert one.visible("compareNotes")
    assert "left out" in one.text("compareNotes")


def test_a_left_out_plot_is_said_in_the_window_s_words_from_the_facts(view) -> None:
    one = view()
    one.bridge._comparison.notes = ["core sentence"]
    one.bridge._comparison.clashes = [("vg", "ig", [("ig", "A", "")])]
    one.bridge.runsChanged.emit()
    one.shown.settle()
    assert one.text("compareNotes") == (
        "Plot ig against vg left out: not the same quantity (ig in A and in no unit)."
    )
