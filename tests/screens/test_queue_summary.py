"""The queue's summary (M6.4 Q4, step 7c): an entry that was confirmed before its run
(F9) shows the lines it was confirmed with, folded to the first one under "Show more";
a series is confirmed per value, so each of its runs shows the lines of its own value.
Fake state `queue-confirm`: three waiting entries, the first two a series of two values
(three lines each, the value in the first), the third with its own two."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from PySide6.QtCore import Qt

from tools.fakes import run as run_fake
from tests.bridges_support import until
from tests.experiments_screen_support import Make
from tests.experiment_page_support import open_run
from tests.item_walk import items_named
from tests.screens.test_experiment_page_queue import (
    draw,
    focus_row,
    open_row_menu,
    row,
    rows,
)

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.experiments_screen_support",
)

FIRST = [line["en"] for line in run_fake.TRANSFER_LINES]
SECOND = [line["en"] for line in run_fake.TRANSFER_LINES_SECOND]
THIRD = [line["en"] for line in run_fake.TRANSFER_LINES_LONG]


def shown(page: Any, position: int) -> list[str]:
    """The summary lines drawn under the row at `position` (visible ones), the no-break spaces
    that keep a number with its unit read as the spaces they stand for."""
    draw(page)
    found = items_named(row(page, position).item(), "summaryLine")
    return [str(i.property("text")).replace("\u00a0", " ") for i in found]


def more(page: Any, position: int) -> Any:
    return row(page, position).named_below("summaryMore")


def queue_page(make: Make) -> Any:
    page = open_run(
        make, "queue-confirm", size=(1120, 1200)
    )  # the card is in view, open or not
    until(lambda: len(rows(page)) == 3, what="three entries")
    return page


def test_each_run_of_a_series_shows_the_summary_of_its_own_value(
    experiments_screen: Make,
) -> None:
    page = queue_page(experiments_screen)
    assert shown(page, 1) == FIRST[:1]
    assert more(page, 1).item().property("text") == "Show more"
    assert shown(page, 2) == SECOND[:1]  # confirmed on its own, not the first's
    assert shown(page, 2) != shown(page, 1)
    assert more(page, 2).item().property("text") == "Show more"
    assert shown(page, 3) == THIRD[:1]


def test_an_entry_without_confirmation_shows_no_summary(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "queue-idle")
    assert page.screen.items("summaryLine") == []
    assert page.screen.items("summaryMore") == []


def test_show_more_by_mouse_opens_every_line_and_show_less_folds_them(
    experiments_screen: Make,
) -> None:
    page = queue_page(experiments_screen)
    page.screen.click(more(page, 1))
    until(lambda: shown(page, 1) == FIRST, what="all the lines")
    assert more(page, 1).item().property("text") == "Show less"
    assert shown(page, 3) == THIRD[:1]  # another entry's summary stays folded
    page.screen.click(more(page, 1))
    until(lambda: shown(page, 1) == FIRST[:1], what="folded again")


def test_the_row_menu_opens_the_summary_by_keys(experiments_screen: Make) -> None:
    page = queue_page(experiments_screen)
    focus_row(page, 1)
    texts = open_row_menu(page, 1)
    assert texts[0] == "Show more" and "Edit" in texts
    page.screen.shown.key(Qt.Key.Key_Return)  # the first item
    until(lambda: shown(page, 1) == FIRST, what="all the lines")
    texts = open_row_menu(page, 1)
    assert texts[0] == "Show less"
    page.screen.shown.key(Qt.Key.Key_Return)
    until(lambda: shown(page, 1) == FIRST[:1], what="folded again")
    assert (
        page.screen.seams.queues[-1].calls == []
    )  # a view change asks the queue nothing


def test_the_menu_of_an_entry_without_a_summary_has_no_show_more(
    experiments_screen: Make,
) -> None:
    page = queue_page(experiments_screen)
    still = page.screen.seams.queues[-1]
    first, second, third = still.scene.queue.entries
    view = run_fake.queue_view(
        **{
            **still.scene.queue.__dict__,
            "entries": (first, replace(second, confirmation=()), third),
        }
    )
    still.scene = replace(still.scene, queue=view)
    still.on_change()
    until(lambda: shown(page, 2) == [], what="the second without a summary")
    assert "Show more" not in open_row_menu(page, 2)


def test_the_summary_follows_the_queue(experiments_screen: Make) -> None:
    page = queue_page(experiments_screen)
    still = page.screen.seams.queues[-1]
    first, second, third = still.scene.queue.entries
    # the first run goes: the second now opens the series
    view = run_fake.queue_view(
        **{**still.scene.queue.__dict__, "entries": (second, third)}
    )
    still.scene = replace(still.scene, queue=view)
    still.on_change()
    until(lambda: len(rows(page)) == 2, what="two entries")
    until(lambda: shown(page, 1) == SECOND[:1], what="the second's summary")
    assert shown(page, 2) == THIRD[:1]
