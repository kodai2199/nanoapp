"""CompareView (M8 step 7b): one card a shared plot with a curve per run, the legend, the plot's switches, the
exports and Esc, on stored runs through the real Compare bridge."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from nanoapp.bridges.compare import Compare
from PySide6.QtCore import Qt

from tests.bridges_support import until
from tests.harness.compare import CompareScreen as View, compare_run, show_view
from tests.runs_support import Rig, rig, shown_folders  # noqa: F401  (fixtures)

pytest_plugins = ("tests.bridges_support",)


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
    assert one.handle("header").property("crumbs").toVariant() == [
        "Runs",
        "Compare · 2 runs",
    ]
    assert not one.handle("loadingLine").shown()
    assert not one.handle("nothingLine").shown()
    assert one.handle("header").property("subtitle") == "A, B"


def test_the_subtitle_reads_each_name_whole_when_a_name_holds_a_middle_dot(
    view,
) -> None:
    folders = [
        compare_run(view.project / "a", "Soglia · 2 misure", vds=0.1),  # type: ignore[attr-defined]
        compare_run(view.project / "b", "Soglia · S1", vds=0.5),  # type: ignore[attr-defined]
    ]
    one = view(folders)
    assert one.handle("header").property("subtitle") == "Soglia · 2 misure, Soglia · S1"


def test_each_card_has_the_legend_of_the_runs(view) -> None:
    one = view()
    for card in one.cards():
        assert one.legend(card) == ["vds = 0.1 V", "vds = 0.5 V"]


def test_the_log_switch_turns_the_y_axis_log_and_back(view) -> None:
    one = view()
    switch = one.cards()[0].part("logSwitch")
    assert switch.property("checked") is False
    one.shown.click(switch)
    one.shown.settle()
    assert switch.property("checked") is True
    assert all(s["feed"].logY for s in one.bridge.plots[0]["series"])
    assert not any(s["feed"].logY for s in one.bridge.plots[1]["series"])
    assert one.cards()[1].part("logSwitch").property("checked") is False
    one.shown.click(switch)
    one.shown.settle()
    assert switch.property("checked") is False


def test_the_l_key_on_the_plot_and_the_switch_agree(view) -> None:
    one = view()
    card = one.cards()[0]
    card.part("plotItem").forceActiveFocus()
    one.shown.key(Qt.Key.Key_L)
    one.shown.settle()
    assert card.part("logSwitch").property("checked") is True


def test_export_png_and_csv_write_into_the_first_runs_exports_and_say_so(view) -> None:
    one = view()
    exports = one.folders[0] / "exports"
    assert not one.handle("showFolder").property("enabled")
    one.shown.click(one.handle("exportPng"))
    assert one.text("noteLine") == "Exporting…"  # the first figure may take a while
    until(lambda: (exports / "compare-vg-ig.png").is_file(), what="the PNGs")
    one.shown.wait_until(lambda: "Exported" in one.text("noteLine"), "the note")
    assert (exports / "compare-vg-i.png").is_file()
    one.shown.click(one.handle("exportCsv"))
    until(lambda: (exports / "compare.csv").is_file(), what="the CSV")
    one.shown.wait_until(lambda: "compare.csv" in one.text("noteLine"), "the CSV note")
    assert one.handle("showFolder").property("enabled")


def test_show_folder_opens_the_exports_folder(view, shown_folders) -> None:  # noqa: F811
    one = view()
    one.shown.click(one.handle("exportCsv"))
    one.shown.wait_until(
        lambda: one.handle("showFolder").property("enabled"), "an export"
    )
    one.shown.click(one.handle("showFolder"))
    until(lambda: shown_folders, what="the folder")
    assert shown_folders == [one.folders[0] / "exports"]


def test_esc_and_the_buttons_say_back(view) -> None:
    one = view()
    window = one.shown.window
    one.handle("").forceActiveFocus()
    one.shown.key(Qt.Key.Key_Escape)
    assert window.property("backs") == 1
    one.shown.click(one.handle("backButton"))
    assert window.property("backs") == 2
    one.shown.click(one.handle("header.firstLink"))
    assert window.property("backs") == 3


def test_esc_on_a_plot_with_a_reading_only_lets_go_of_the_reading(view) -> None:
    one = view()
    plot = one.cards()[0].part("plotItem")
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
    one.visible("nothingLine")
    assert not one.handle("exportPng").property("enabled")
    assert "no plot in common" in one.text("noteLine")


def test_a_left_out_plot_is_said_in_the_window_s_words_from_the_facts(view) -> None:
    one = view()
    assert not one.handle("notesLine").shown()
    one.bridge._comparison.notes = ["core sentence"]
    one.bridge._comparison.clashes = [("vg", "ig", [("ig", "A", "")])]
    one.bridge.runsChanged.emit()
    one.shown.settle()
    assert one.text("notesLine") == (
        "Plot ig against vg left out: not the same quantity (ig in A and in no unit)."
    )


@pytest.mark.parametrize("size", [(1920, 1080), (2560, 1440)])
def test_a_card_takes_the_plot_share_of_the_window_and_clips_nothing(
    view, size: tuple[int, int]
) -> None:
    one = view(width=size[0], height=size[1])
    for card in one.cards():
        assert card.item().height() == pytest.approx(0.7 * size[1], abs=1.5)
        for part in ("logSwitch", "plotItem", "plotItem.legendView"):
            inner = card.part(part)
            if not inner.shown():
                continue
            box = inner.rect_in(card)
            assert 0 <= box.top() and box.bottom() <= card.item().height() + 0.5, part


def test_a_window_too_short_for_the_share_shows_the_whole_card(view) -> None:
    one = view(width=1000, height=500)
    body = one.handle("body").item()
    card = one.cards()[0].item()
    assert card.height() <= body.height() + 0.5
    assert card.height() >= 280  # Theme.cardMinWidth


def test_a_held_range_gives_the_fit_switch_and_the_outside_note(view) -> None:
    held = ({"x": "vg", "y": "i", "y_range": [0, 3.5e-9]},)
    folders = [
        compare_run(view.project / "a", "A", vds=0.1, plots=held),  # type: ignore[attr-defined]
        compare_run(view.project / "b", "B", vds=0.5, scale=2.0, plots=held),  # type: ignore[attr-defined]
    ]
    one = view(folders)
    card = one.cards()[0]
    fit, note = card.part("fitSwitch"), card.part("outsideNote")
    assert fit.shown() and fit.property("checked") is False
    assert note.property("text") == "14 points outside the range"  # 6 of A and 8 of B
    one.shown.click(fit)
    one.shown.settle()
    assert fit.property("checked") is True
    until(
        lambda: not note.shown(), what="the note to go"
    )  # the feeds redraw on their timers


def test_the_plots_not_in_every_run_are_named_in_the_notes_line(view) -> None:
    gate = {"x": "vg", "y": "i", "title": {"en": "V_g and i", "it": "V_g e i"}}
    drain = {"x": "ig", "y": "i", "title": {"en": "V_ds and i", "it": "V_ds e i"}}
    shared = {"x": "vg", "y": "ig"}
    a = compare_run(view.project / "x", "X", plots=(shared, gate))
    b = compare_run(view.project / "y", "Y", plots=(shared, drain))
    one = view([a, b])
    one.visible("notesLine")
    assert one.text("notesLine") == "Not in every run, left out: V_g and i; V_ds and i."
    one.bridge._context.language = "it"  # the page words it again from the titles
    one.bridge.runsChanged.emit()
    one.shown.settle()
    assert [p["title"] for p in one.bridge.notes[-1]["leftOut"]] == [
        "V_g e i",
        "V_ds e i",
    ]
