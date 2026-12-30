"""Series in the queue on the experiment's page (M8.1, part G): several waiting runs chosen with
Shift and Ctrl (as in Runs), "Repeat as a series…" on the menu and on S opening the one series dialog
with the targets the chosen runs share, a band and a heading per series, and Remove on the heading.
Built on the fake queue (`tools.fakes.run`), whose calls are recorded; the shared targets and
the series it answers are set per test."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from PySide6.QtCore import QPoint, QObject, QPointF, Qt
from PySide6.QtTest import QTest

from nanoapp_core.runcontrol import Request
from tests.bridges_support import until
from tests.harness.experiments import Make
from tests.harness.page import PageScreen, open_run, queue_card, reveal
from tests.screens.test_experiment_page_queue import (
    open_series,
    form_page,
    core_says,
    draw,
    focus_row,
    queue_calls,
    row,
    row_menus,
    rows,
    series_says,
    type_series,
)
from tools.fakes import run as run_fake

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


def page_of(make: Make) -> PageScreen:
    """The form's page in a window tall enough for the queue under it to be clicked."""
    return open_run(make, "form", size=(1120, 1500))


def block(step: int, of: int, value: float, series: str = "s1") -> dict[str, Any]:
    return {
        "id": series,
        "step": step,
        "of": of,
        "value": {"name": "temperature", "unit": "K", "set": value},
    }


def entry(entry_id: int, series: dict[str, Any] | None = None) -> Any:
    request = Request(run_fake.FORM_REF, {"vds": 0.1 * entry_id}, series=series)
    return run_fake.make_entry(entry_id, 0.1 * entry_id, request=request)


def waiting(page: PageScreen, *entries: Any) -> None:
    """The queue now has `entries`, and its list is open (the chip's click)."""
    core_says(page, entries=tuple(entries))
    queue_card(page)
    draw(page)


def repeat_dialog(page: PageScreen, part: str = "") -> Any:
    """The series dialog of the queue's list (the form's has its own, `dialogs.seriesDialog`)."""
    return page.screen.find("queueList").part(
        "seriesDialog" + (f".{part}" if part else "")
    )


def click_row(page: PageScreen, position: int, modifiers: Any = None) -> None:
    """A click on the run at `position`, keys held, away from its ⋯ button."""
    draw(page)
    reveal(page, row(page, position))
    item = row(page, position).item()
    point = item.mapToScene(QPointF(item.width() * 0.3, item.height() / 2)).toPoint()
    QTest.mouseClick(
        page.screen.shown.window,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier if modifiers is None else modifiers,
        point,
    )
    page.screen.shown.settle()


def chosen(page: PageScreen) -> list[int]:
    """The positions of the runs shown as chosen."""
    draw(page)
    return [
        int(r.property("position"))
        for r in [row(page, n) for n in range(1, len(rows(page)) + 1)]
        if r.property("selected")
    ]


def headings(page: PageScreen) -> list[str]:
    draw(page)
    return [str(h.property("text")) for h in page.screen.items("seriesHeading")]


def open_repeat(page: PageScreen, position: int) -> None:
    focus_row(page, position)
    page.screen.shown.key(Qt.Key.Key_Menu)
    until(
        lambda: any(m["opened"] for m in row_menus(page, position)),
        what="the row menu",
    )
    items = next(m["texts"] for m in row_menus(page, position) if m["opened"])
    for _ in range(items.index("Repeat as a series…")):
        page.screen.shown.key(Qt.Key.Key_Down)
    page.screen.shown.key(Qt.Key.Key_Return)
    until(
        lambda: repeat_dialog(page).property("opened"),
        what="the series dialog",
    )
    page.screen.shown.settle()


# 1. choosing several runs


def test_ctrl_and_shift_click_choose_runs_as_the_runs_list_does(
    experiments_screen: Make,
) -> None:
    page = page_of(experiments_screen)
    waiting(page, *(entry(i) for i in range(1, 6)))
    assert chosen(page) == []
    click_row(page, 2)
    assert chosen(page) == []  # one run is the focused one, not a choice
    click_row(page, 4, CTRL)  # the focused run and this one
    assert chosen(page) == [2, 4]
    click_row(page, 4, CTRL)  # a second Ctrl+click takes it out
    assert chosen(page) == [2]
    click_row(page, 5, SHIFT)  # from the last click to this run
    assert chosen(page) == [4, 5]
    click_row(page, 3)  # a plain click goes back to one
    assert chosen(page) == []


def test_shift_arrows_and_ctrl_a_choose_too_and_a_hold_point_is_not_a_run(
    experiments_screen: Make,
) -> None:
    page = page_of(experiments_screen)
    waiting(page, entry(1), entry(2), run_fake.make_hold(9), entry(3))
    focus_row(page, 1)
    page.screen.shown.key(Qt.Key.Key_Down, SHIFT)
    page.screen.shown.key(Qt.Key.Key_Down, SHIFT)  # over the hold point
    page.screen.shown.key(Qt.Key.Key_Down, SHIFT)
    page.screen.shown.settle()
    assert chosen(page) == [1, 2, 3]
    page.screen.shown.key(Qt.Key.Key_Up)  # a plain move goes back to one
    page.screen.shown.settle()
    assert chosen(page) == []
    page.screen.shown.key(Qt.Key.Key_A, CTRL)  # all the runs, not the hold point
    page.screen.shown.settle()
    assert chosen(page) == [1, 2, 3]


def test_a_choice_that_loses_a_run_keeps_the_others(experiments_screen: Make) -> None:
    page = page_of(experiments_screen)
    waiting(page, entry(1), entry(2), entry(3))
    click_row(page, 1)
    click_row(page, 3, SHIFT)
    assert chosen(page) == [1, 2, 3]
    waiting(page, entry(2), entry(3))
    assert chosen(page) == [1, 2]  # the positions of the two left


# 2. "Repeat as a series…"


def test_repeat_as_a_series_opens_the_one_dialog_with_the_targets_the_runs_share(
    experiments_screen: Make,
) -> None:
    page = page_of(experiments_screen)
    waiting(page, entry(1), entry(2), entry(3))
    page.screen.seams.queues[-1].shared = ("vds",)
    series_says(page, ((0.1, 0.2), None))
    click_row(page, 1)
    click_row(page, 2, SHIFT)
    open_repeat(page, 2)
    assert ("shared_targets", (1, 2)) in queue_calls(page, "shared_targets")
    combo = repeat_dialog(page, "parameterBox")
    assert [str(m["value"]) for m in combo.property("model").toVariant()] == ["vds"]
    wait = repeat_dialog(page, "waitSwitch")
    assert wait.property("label") == "Wait for me between steps"
    type_series(page, "0.1, 0.2")
    line = str(repeat_dialog(page, "previewLine").property("text"))
    assert line.startswith("That makes 4 runs in 2 steps: 0.1, 0.2")
    page.screen.shown.key(Qt.Key.Key_Return, CTRL)
    until(lambda: queue_calls(page, "repeat_series"), what="repeat asked")
    assert queue_calls(page, "repeat_series") == [
        (
            "repeat_series",
            (1, 2),
            "vds",
            "0.1, 0.2",
            False,
            {"tolerance": "0.1", "dwell": "60", "timeout": "1800"},  # core ignores
        )
    ]


def test_with_no_choice_it_repeats_the_one_run_and_says_between_runs(
    experiments_screen: Make,
) -> None:
    page = page_of(experiments_screen)
    waiting(page, entry(1), entry(2))
    page.screen.seams.queues[-1].shared = ("vds",)
    series_says(page, ((0.1, 0.2, 0.3), None))
    open_repeat(page, 2)
    assert repeat_dialog(page, "waitSwitch").property("label") == (
        "Wait for me between runs"
    )
    type_series(page, "0.1:0.3:0.1")
    page.screen.shown.key(Qt.Key.Key_Return, CTRL)
    until(lambda: queue_calls(page, "repeat_series"), what="repeat asked")
    assert queue_calls(page, "repeat_series")[0][1] == (2,)


def test_the_s_key_asks_for_the_series_of_the_run_and_the_keys_line_says_so(
    experiments_screen: Make,
) -> None:
    page = page_of(experiments_screen)
    waiting(page, entry(1), entry(2))
    page.screen.seams.queues[-1].shared = ("vds",)
    focus_row(page, 1)
    draw(page)
    caps = [
        str(c.property("text"))
        for c in row(page, 1).item().findChildren(QObject)
        if c.property("text") in ("series", "select")
    ]
    assert caps == ["select", "series"]
    page.screen.shown.key(Qt.Key.Key_S)
    until(
        lambda: repeat_dialog(page).property("opened"),
        what="the series dialog",
    )


def test_the_dialog_of_the_form_is_still_the_add_mode(
    experiments_screen: Make,
) -> None:
    page = page_of(experiments_screen)
    series_says(page, ((0.3,), None))
    page.screen.focus_on(page.visible("form.addSeriesButton"))
    page.screen.shown.key(Qt.Key.Key_Return)
    until(
        lambda: page.handle("dialogs.seriesDialog").property("opened"),
        what="the series dialog",
    )
    dialog = page.handle("dialogs.seriesDialog")
    assert dialog.property("title") == "Add a series"
    assert not dialog.property("repeating")


# 3. band and heading


def test_the_runs_of_a_series_sit_under_one_heading_each(
    experiments_screen: Make,
) -> None:
    page = page_of(experiments_screen)
    waiting(
        page,
        entry(1),
        entry(2, block(3, 30, 80.0)),
        entry(3, block(4, 30, 90.0)),
        run_fake.make_hold(8),
        entry(4, block(5, 30, 100.0)),
        entry(5, block(1, 2, 5.0, series="s2")),
        entry(6, block(2, 2, 6.0, series="s2")),
    )
    assert headings(page) == [
        "Series 1 · step 3 of 30, 80 K",
        "Series 2 · step 1 of 2, 5 K",
    ]
    # ordinary rows: the numbers, moves and menus stay
    assert [r[0] for r in rows(page)] == [1, 2, 3, 4, 5, 6]


def test_the_heading_says_it_in_italian(experiments_screen: Make) -> None:
    page = page_of(experiments_screen)
    waiting(page, entry(1, block(3, 30, 80.0)), entry(2, block(4, 30, 90.0)))
    assert page.screen.shown.bridges.language.setLanguage("it")
    page.screen.shown.settle()
    assert headings(page) == ["Serie 1 · passo 3 di 30, 80 K"]


def test_removing_from_the_heading_removes_the_series(
    experiments_screen: Make,
) -> None:
    page = page_of(experiments_screen)
    waiting(page, entry(1), entry(2, block(3, 30, 80.0)), entry(3, block(4, 30, 90.0)))
    draw(page)
    heading = page.screen.items("seriesHeading")[0]
    reveal(page, heading)
    page.screen.click(heading.part("moreButton"))
    until(lambda: heading.part("menu").property("opened"), what="the heading menu")
    texts = [
        str(i.get("text", ""))
        for i in heading.part("menu").property("items").toVariant()
        if not i.get("separator")
    ]
    assert texts == ["Remove"]
    page.screen.shown.key(Qt.Key.Key_Down)
    page.screen.shown.key(Qt.Key.Key_Return)
    until(lambda: queue_calls(page, "remove_series"), what="remove asked")
    assert queue_calls(page, "remove_series") == [("remove_series", "s1")]


@pytest.mark.parametrize(
    "change, kept",
    [({"unit": "kV"}, ""), ({"type": "int"}, ""), ({"label": "Drain"}, "100, 200")],
)
def test_values_typed_for_a_series_stay_only_under_their_unit_and_type(
    experiments_screen: Make, change: dict[str, str], kept: str
) -> None:
    page = form_page(experiments_screen)
    screen = page.screen
    run = screen.shown.bridges.run
    ref = run.experiment["ref"]
    series_says(page, ((100.0, 200.0), None))
    open_series(page)
    name = page.handle("dialogs.seriesDialog").property("parameter")
    field = page.handle("dialogs.seriesDialog.valuesField")
    offers = screen.seams.scene.offers
    offer = next(o for o in offers if o.ref == ref)
    unit = next(s for s in offer.parameters if s.name == name).unit
    assert field.property("label") == f"Values ({unit})"
    type_series(page, "100, 200")

    free = {"min": None, "max": None, "step": None, "slider": None}
    specs = tuple(
        replace(s, **change, **free) if s.name == name else s for s in offer.parameters
    )
    screen.offer_now(
        tuple(replace(o, parameters=specs) if o.ref == ref else o for o in offers)
    )
    screen.shown.bridges.experiments.reload()
    until(
        lambda: any(
            p["name"] == name
            and all(p[k] == v for k, v in change.items() if k != "type")
            and (change.get("type") != "int" or p["kind"] == "integer")
            for p in run.experiment["parameters"]
        ),
        what="the new description",
    )
    screen.shown.settle()
    assert str(field.property("text")) == kept
    assert field.property("label") == f"Values ({change.get('unit', unit)})"


def clicks_at(page: PageScreen, item: Any, down: float) -> list[bool]:
    """A press `down` pixels into `item`, the pointer's 1 px of unsteadiness, the release."""
    clicked: list[bool] = []
    item.clicked.connect(lambda: clicked.append(True))
    at = item.mapToScene(QPointF(item.width() * 0.3, down)).toPoint()
    window, none = page.screen.shown.window, Qt.KeyboardModifier.NoModifier
    QTest.mousePress(window, Qt.MouseButton.LeftButton, none, at)
    draw(page)
    QTest.mouseMove(window, at + QPoint(1, 0))
    page.screen.shown.settle()
    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, none, at + QPoint(1, 0))
    page.screen.shown.settle()
    return clicked


def test_a_click_on_a_run_cut_by_the_top_of_the_list_reaches_it(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "form", size=(1120, 768))
    waiting(page, *(entry(n) for n in range(1, 13)))
    click_row(page, 2)  # the focus by the mouse: no run shows its keys line
    draw(page)
    item = row(page, 4).item()
    area = item.parentItem()
    while area.property("contentY") is None:
        area = area.parentItem()
    hidden = item.height() / 2
    area.setProperty(
        "contentY",
        item.mapToItem(area.property("contentItem"), QPointF(0, 0)).y() + hidden,
    )
    draw(page)
    held = area.property("contentY")
    assert clicks_at(page, item, hidden + 2)
    assert area.property("contentY") == held


def test_a_click_under_the_run_that_has_the_keys_line_reaches_its_row(
    experiments_screen: Make,
) -> None:
    """The keys line folds as its run loses the focus: not before the button is let go."""
    page = page_of(experiments_screen)
    waiting(page, *(entry(n) for n in range(1, 6)))
    focus_row(page, 1)
    draw(page)
    assert row(page, 1).part("keysLine").shown()
    assert clicks_at(page, row(page, 3).item(), 8)
