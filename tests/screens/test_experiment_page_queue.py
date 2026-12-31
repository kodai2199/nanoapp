"""The queue on the experiment's page (M6 step 9, part D): "Add to runs queue" and its keys, the
queue card (entries, count), its keys, running the queue, the held states in words and the
series dialog. Built on the fake's queue states (`tools.fakes.run`: `queue`, `queue-idle`,
`queue-held-*`), whose queue shows one view and does nothing asked (its calls are recorded;
`core_says` plays the core's answer). Italian is not asserted (part F)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from PySide6.QtCore import QObject, Qt

from tools.fakes import run as run_fake
from nanoapp_core.wiring import Candidate
from nanoapp_sdk.problem import Problem
from nanoapp.bridges.base import said
from tests.bridges_support import until
from tests.harness.page import (
    open_run,
    PageScreen,
    press,
    queue_card,
    queue_cards,
    queue_chips,
    queue_popup,
)
from tests.harness.experiments import Make

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

CTRL = Qt.KeyboardModifier.ControlModifier
CTRL_SHIFT = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier


def queue_calls(page: PageScreen, name: str) -> list[tuple[Any, ...]]:
    return [c for c in page.screen.seams.queues[-1].calls if c[0] == name]


def core_says(page: PageScreen, **changes: Any) -> None:
    """The core's queue now says `changes` (what the fake queue was asked to do is not
    done by it): the bridge reads it as it does the real one."""
    still = page.screen.seams.queues[-1]
    view = run_fake.make_queue_view(**{**still.scene.queue.__dict__, **changes})
    still.scene = replace(still.scene, queue=view)
    still.on_change()
    queue = page.screen.shown.bridges.queue
    until(
        lambda: [e["id"] for e in queue.entries] == [e.id for e in view.entries],
        what="the queue",
    )
    until(lambda: queue.on == view.on, what="the queue on")
    page.screen.shown.settle()


def refuse(
    page: PageScreen, action: str, code: str, facts: dict[str, Any] | None = None
) -> str:
    """The bridge refuses `action` with the problem `code` and `facts`: what the page's message
    line says."""
    page.screen.shown.bridges.queue.refusedProblem.emit(
        action, said(Problem(code, facts or {}))
    )
    page.screen.shown.settle()
    return message(page)


def message(page: PageScreen) -> str:
    found = page.present("messageLine")
    return str(found[0].property("text")) if found else ""


def rows(page: PageScreen) -> list[tuple[int, str, str, str]]:
    draw(page)
    return [
        (
            int(h.property("position")),
            str(h.property("experiment")),
            str(h.property("parameters")),
            str(h.property("tagText")),
        )
        for h in slots(page, hold=False)
    ]


def slots(page: PageScreen, hold: bool) -> list[Any]:
    """The shown rows (`hold` False) or hold points of the queue card, in order."""
    view = queue_card(page, "rows")
    found = []
    for i in range(view.count()):
        slot = view.at(i)
        if slot.property("hold") == hold and slot.part("row").shown():
            found.append(slot.part("row"))
    return found


def draw(page: PageScreen) -> None:
    """The window drawn (a layout is only done when it is: items come to their places)."""
    for _ in range(3):
        page.screen.shown.window.grabWindow()
        page.screen.shown.settle()


def count_text(page: PageScreen) -> str:
    return str(queue_card(page, "countTag").property("text"))


AMBER = "#9a5b00"
RED = "#b42318"


def form_page(make: Make, state: str = "form") -> PageScreen:
    return open_run(make, state)


def add_by_keys(page: PageScreen) -> None:
    page.screen.shown.key(Qt.Key.Key_Return, CTRL_SHIFT)


# 1. "Add to runs queue" and the queue card


def test_a_form_with_nothing_waiting_has_no_queue_chip_but_the_two_buttons(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen)
    assert queue_chips(page.screen) == []
    assert queue_cards(page.screen) == []
    add = page.visible("form.addToQueueButton")
    series = page.visible("form.addSeriesButton")
    assert add.property("text") == "Add to runs queue"
    assert series.property("text") == "Repeat as a series…"
    assert add.property("enabled") and series.property("enabled")


def test_the_card_lists_the_entries_with_what_differs_and_next_on_the_first(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-idle")
    draw(page)
    assert queue_cards(page.screen) == []  # only the closed list has the card
    assert rows(page) == [
        (1, "Transfer curve", "vds = 0.2 V", "next"),
        (2, "Transfer curve", "vds = 0.5 V", ""),
        (3, "Transfer curve", "vds = 1 V", ""),
    ]
    assert count_text(page) == "3 waiting"


def test_an_entry_that_differs_in_several_parameters_says_each(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen)
    entry = run_fake.entries(0.3)[0]
    entry = replace(entry, differs=(("vds", 0.3, "V"), ("n", 5, ""), ("mode", "b", "")))
    core_says(page, entries=(entry,))
    assert rows(page)[0][2] == "vds = 0.3 V · n = 5 · mode = b"


def test_an_entry_says_none_for_a_role_left_empty(experiments_screen: Make) -> None:
    page = form_page(experiments_screen)
    entry = run_fake.entries(0.3)[0]
    entry = replace(entry, differs=(("gate", None, None), ("drain", "smu1:a", None)))
    core_says(page, entries=(entry,))
    assert rows(page)[0][2] == "gate = None · drain = smu1:a"


def test_the_add_button_adds_the_form_as_it_stands(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen)
    screen = page.screen
    screen.focus_on(page.inputs()[0])
    screen.shown.key(Qt.Key.Key_A, CTRL)
    screen.shown.type("0.7")
    screen.focus_on(page.visible("form.addToQueueButton"))
    screen.shown.key(Qt.Key.Key_Return)
    until(lambda: queue_calls(page, "add"), what="the queue asked to add")
    request = queue_calls(page, "add")[0][1]
    assert float(request.values["vds"]) == 0.7


def test_ctrl_shift_enter_adds_from_anywhere_on_the_page_once_each(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen)
    screen = page.screen
    places = [
        page.inputs()[0],
        page.visible("details.nameField.field"),
        page.visible("details.notesField.field"),
        page.visible("header.backButton"),
        page.visible("form.startButton"),
        page.visible("form.addSeriesButton"),
    ]
    for turn, place in enumerate(places, start=1):
        screen.focus_on(place)
        add_by_keys(page)
        until(lambda: len(queue_calls(page, "add")) == turn, what=f"add {turn}")
    screen.shown.settle()
    assert len(queue_calls(page, "add")) == len(places)
    assert [c for c in page.calls if c[0] == "start"] == []


def test_the_notes_typed_are_kept_before_the_form_is_added(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen)
    screen = page.screen
    screen.focus_on(page.visible("details.notesField.field"))
    screen.shown.type("warm start")
    add_by_keys(page)
    until(lambda: queue_calls(page, "add"), what="an add")
    assert queue_calls(page, "add")[0][1].notes == "warm start"
    assert [c for c in page.calls if c[0] == "start"] == []


def test_adding_works_while_a_run_goes(experiments_screen: Make) -> None:
    page = form_page(experiments_screen, "running")
    add_by_keys(page)
    until(lambda: queue_calls(page, "add"), what="an add during a run")


@pytest.mark.parametrize(
    ("code", "facts", "words"),
    [
        ("no-experiment", {}, "No experiment is open"),
        ("missing-role", {"role": "gate"}, "gate needs a channel"),
        ("error", {"detail": "The gate is out of range"}, "The gate is out of range"),
    ],
)
def test_a_refused_add_is_said_as_the_page_says_refusals(
    experiments_screen: Make, code: str, facts: dict[str, Any], words: str
) -> None:
    page = form_page(experiments_screen)
    assert refuse(page, "add", code, facts) == f"Could not add to the queue: {words}"


def test_the_refusal_goes_with_its_close_button_and_with_the_next_add(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen)
    refuse(page, "add", "no-experiment")
    assert message(page) != ""
    page.screen.focus_on(page.inputs()[0])
    add_by_keys(page)
    page.screen.shown.settle()
    assert message(page) == ""


# 2. the card's keys on a focused entry


def row(page: PageScreen, position: int) -> Any:
    return slots(page, hold=False)[position - 1]


def focus_row(page: PageScreen, position: int) -> None:
    draw(page)
    row(page, position).item().forceActiveFocus(Qt.FocusReason.TabFocusReason)
    page.screen.shown.settle()
    assert focused_position(page) == position


def focused_position(page: PageScreen) -> int:
    for found in slots(page, hold=False):
        if page.has_focus(found):
            return int(found.property("position"))
    return 0


def focus_on_row(page: PageScreen, position: int) -> None:
    until(
        lambda: focused_position(page) == position, what=f"the focus on row {position}"
    )


def waiting_ids(*ids: int) -> tuple[Any, ...]:
    by_id = {e.id: e for e in run_fake.entries(0.2, 0.5, 1.0)}
    return tuple(by_id[i] for i in ids)


def test_alt_up_and_alt_down_ask_the_queue_to_move_the_entry(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-idle")
    focus_row(page, 2)
    page.screen.shown.key(Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    until(lambda: queue_calls(page, "move"), what="a move")
    assert queue_calls(page, "move") == [("move", 2, -1)]
    page.screen.shown.key(Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
    until(lambda: len(queue_calls(page, "move")) == 2, what="a second move")
    assert queue_calls(page, "move")[1] == ("move", 2, 1)


def test_enter_on_an_entry_edits_it_and_the_form_shows_its_values(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-idle")
    focus_row(page, 2)
    page.screen.shown.key(Qt.Key.Key_Return)
    until(lambda: queue_calls(page, "take"), what="the entry taken")
    assert queue_calls(page, "take") == [("take", 2)]
    page.screen.shown.settle()
    until(lambda: float(page.run.values["vds"]) == 0.5, what="the form filled")
    assert str(page.inputs()[0].property("text")) == "0.5"


def test_the_edit_link_of_the_focused_entry_edits_it(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-idle")
    focus_row(page, 1)
    draw(page)
    body = page.visible("body").item()  # the keys line grew the row: show it
    body.setProperty("contentY", body.property("contentHeight") - body.height())
    draw(page)
    page.screen.click(row(page, 1).part("editLink"))
    until(lambda: queue_calls(page, "take"), what="the entry taken")
    assert queue_calls(page, "take") == [("take", 1)]


def test_edit_while_a_run_goes_is_refused_and_says_so(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue")
    focus_row(page, 1)
    page.screen.shown.key(Qt.Key.Key_Return)
    until(lambda: message(page) != "", what="the refusal")
    assert message(page) == "The form cannot be changed while a run goes"
    assert queue_calls(page, "take") == []
    assert len(rows(page)) == 3


def test_the_arrows_without_alt_walk_the_entries_and_stop_at_the_ends(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-idle")
    focus_row(page, 1)
    page.screen.shown.key(Qt.Key.Key_Up)
    assert focused_position(page) == 1
    page.screen.shown.key(Qt.Key.Key_Down)
    focus_on_row(page, 2)
    page.screen.shown.key(Qt.Key.Key_Down)
    focus_on_row(page, 3)
    page.screen.shown.key(Qt.Key.Key_Up)
    focus_on_row(page, 2)
    assert queue_calls(page, "move") == []


def test_focus_follows_the_entry_that_was_moved(experiments_screen: Make) -> None:
    page = form_page(experiments_screen, "queue-idle")
    focus_row(page, 2)
    page.screen.shown.key(Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
    until(lambda: queue_calls(page, "move"), what="the move")
    core_says(page, entries=waiting_ids(1, 3, 2))
    focus_on_row(page, 3)
    assert rows(page)[2][2] == "vds = 0.5 V"
    page.screen.shown.key(Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    core_says(page, entries=waiting_ids(1, 2, 3))
    focus_on_row(page, 2)


def test_focus_stays_in_place_after_a_remove_and_on_the_last_one_after_the_last(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-idle")
    focus_row(page, 2)
    page.screen.shown.key(Qt.Key.Key_Delete)
    until(lambda: queue_calls(page, "remove"), what="the remove")
    core_says(page, entries=waiting_ids(1, 3))
    focus_on_row(page, 2)
    assert rows(page)[1][2] == "vds = 1 V"
    page.screen.shown.key(Qt.Key.Key_Delete)
    core_says(page, entries=waiting_ids(1))
    focus_on_row(page, 1)


def test_focus_goes_to_add_another_run_when_the_last_entry_goes_in_a_going_queue(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue")
    core_says(page, entries=waiting_ids(1))
    focus_row(page, 1)
    page.screen.shown.key(Qt.Key.Key_Delete)
    core_says(page, entries=())
    until(
        lambda: page.has_focus(queue_popup(page.screen).part("addButton")),
        what="the add another run button",
    )


def test_the_list_closes_when_the_last_entry_goes_and_nothing_goes(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-idle")
    core_says(page, entries=waiting_ids(1))
    focus_row(page, 1)
    page.screen.shown.key(Qt.Key.Key_Delete)
    core_says(page, entries=())
    until(
        lambda: not queue_popup(page.screen).property("opened"),
        what="the list closed",
    )
    assert queue_chips(page.screen) == []


def many(page: PageScreen, count: int) -> None:
    core_says(page, entries=run_fake.entries(*[0.01 * (i + 1) for i in range(count)]))
    draw(page)


def test_fifty_entries_scroll_inside_the_list_and_neither_it_nor_the_page_grows(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-idle")
    many(page, 12)
    queue_card(page)
    popup = queue_popup(page.screen)
    body = float(page.visible("body").property("contentHeight"))
    many(page, 50)
    assert count_text(page) == "50 waiting"
    window = float(page.screen.shown.window.height())
    assert float(popup.property("height")) <= window
    assert float(page.visible("body").property("contentHeight")) == pytest.approx(
        body, abs=2
    )
    listing = queue_card(page, "list")
    assert listing.property("contentHeight") > listing.property("height") * 2


# 3. running the queue, and a held queue


def visible_one(page: PageScreen, name: str) -> Any:
    """`name` on the page, or `queueCard.<part>` in the queue's list (opened first)."""
    if name.startswith("queueCard."):
        found = queue_card(page, name.removeprefix("queueCard."))
        draw(page)
        assert found.shown(), f"{name!r} not shown"
        return found
    draw(page)
    return page.visible(name)


def click_on(page: PageScreen, name: str) -> None:
    """Click `name` once the page has scrolled it into view (the focus takes it there)."""
    visible_one(page, name).item().forceActiveFocus(Qt.FocusReason.TabFocusReason)
    page.screen.shown.settle()
    page.screen.click(visible_one(page, name))


def text_of(page: PageScreen, name: str) -> str:
    return str(visible_one(page, name).property("text"))


def test_run_the_queue_is_offered_when_nothing_goes_and_asks_the_queue(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-idle")
    assert (
        visible_one(page, "queueCard.runQueueButton").property("text")
        == "Run the queue"
    )
    click_on(page, "queueCard.runQueueButton")
    until(lambda: queue_calls(page, "run"), what="the queue asked run")
    assert queue_calls(page, "run") == [("run",)]
    core_says(page, on=True, position=1, total=3)  # it runs: entries still wait
    assert count_text(page) == "3 waiting"
    assert not queue_card(page, "runQueueButton").shown()


def hold_after_shown(page: PageScreen) -> tuple[bool, bool, bool]:
    """(Hold after this run, the line, Undo) as the header shows them."""
    draw(page)
    return tuple(  # type: ignore[return-value]
        bool(page.present(path))
        for path in (
            "header.holdAfterButton",
            "header.holdsAfterLine",
            "header.undoHoldButton",
        )
    )


def test_hold_after_this_run_is_a_header_button_that_tells_the_queue(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue")
    assert hold_after_shown(page) == (True, False, False)
    button = visible_one(page, "header.holdAfterButton")
    assert button.property("text") == "Hold after this run"
    click_on(page, "header.holdAfterButton")
    until(lambda: queue_calls(page, "hold_after"), what="hold_after")
    assert queue_calls(page, "hold_after") == [("hold_after", True)]


def test_once_asked_the_header_says_where_it_holds_and_offers_undo(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-holds")  # a hold at the top
    assert hold_after_shown(page) == (False, True, True)
    line = visible_one(page, "header.holdsAfterLine")
    assert line.property("text") == "Holds after run 2 of 5"
    assert line.property("color").name() == AMBER
    assert visible_one(page, "header.undoHoldButton").property("text") == "Undo"
    click_on(page, "header.undoHoldButton")
    until(lambda: queue_calls(page, "hold_after"), what="hold_after")
    assert queue_calls(page, "hold_after") == [("hold_after", False)]


def test_ctrl_h_holds_after_this_run_and_takes_it_back(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue")
    page.screen.shown.key(Qt.Key.Key_H, CTRL)
    until(lambda: queue_calls(page, "hold_after"), what="hold_after")
    assert queue_calls(page, "hold_after") == [("hold_after", True)]
    core_says(page, hold_after=True)
    page.screen.shown.key(Qt.Key.Key_H, CTRL)
    until(lambda: len(queue_calls(page, "hold_after")) == 2, what="the undo")
    assert queue_calls(page, "hold_after")[1] == ("hold_after", False)


def test_the_header_and_the_status_line_say_which_run_while_the_queue_is_on(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue")
    assert (
        text_of(page, "header.stateTag") == "Running · Run 2 of 5"
    )  # one tag, not two
    assert page.texts_at("header.stateTag") == ["Running · Run 2 of 5"]
    status = str(page.visible("shell.statusLine.runLabel").property("text"))
    assert status.startswith("Run 2 of 5")
    assert "Running" in status


def test_start_comes_back_when_the_queue_is_off(experiments_screen: Make) -> None:
    page = form_page(experiments_screen, "queue-idle")
    assert page.present("form.startButton") != []
    core_says(page, on=True, position=1, total=3)
    assert page.present("form.startButton") == []
    core_says(page, on=False, position=None, total=None)
    assert page.present("form.startButton") != []


@pytest.mark.parametrize(
    ("state", "words", "tone", "variant"),
    [
        ("queue-held-stopped", "Stopped by you", AMBER, "accent"),
        (
            "queue-held-failed",
            "Failed: The experiment stopped: division by zero",
            RED,
            "plain",
        ),
        (
            "queue-held-refused",
            "Cannot start: gate is at 2.000 V: bring outputs to zero first",
            AMBER,
            "plain",
        ),
        ("queue-held-point", "Held here, as you asked", AMBER, "accent"),
    ],
)
def test_a_held_queue_says_why_in_its_tone_with_continue_and_clear(
    experiments_screen: Make, state: str, words: str, tone: str, variant: str
) -> None:
    page = form_page(experiments_screen, state)
    assert text_of(page, "queueCard.heldText") == words
    assert visible_one(page, "queueCard.heldText").property("color").name() == tone
    assert visible_one(page, "queueCard.continueButton").property("text") == "Continue"
    # primary only where Continue is the sure next step; it stays enabled, the core says why not
    assert visible_one(page, "queueCard.continueButton").property("variant") == variant
    assert visible_one(page, "queueCard.continueButton").property("enabled")
    assert (
        visible_one(page, "queueCard.clearButton").property("text") == "Clear the queue"
    )


def test_a_hold_that_the_core_sets_shows_and_clears_with_the_queue(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue")
    core_says(page, held=Problem("held-stopped"))
    assert text_of(page, "queueCard.heldText") == "Stopped by you"
    core_says(page, held=None)
    assert not queue_card(page, "heldText").shown()


@pytest.mark.parametrize(
    ("blockers", "problems", "words"),
    [
        (
            (),
            {"vds": Problem("above-max", {"max": 1.0, "unit": "V"})},
            "Cannot start: Drain voltage Vds: at most 1 V",
        ),
        (
            (Problem("no-limits", {"role": "gate"}),),
            {},
            "Cannot start: gate has no limits",
        ),
    ],
)
def test_a_cannot_start_hold_says_the_blocker_or_the_field_in_words(
    experiments_screen: Make,
    blockers: tuple[Any, ...],
    problems: dict[str, Any],
    words: str,
) -> None:
    page = form_page(experiments_screen, "queue-held-stopped")
    held = Problem(
        "held-refused",
        {
            "blockers": [b.to_json() for b in blockers],
            "problems": {name: p.to_json() for name, p in problems.items()},
        },
    )
    core_says(page, held=held)
    assert text_of(page, "queueCard.heldText") == words


def test_continue_asks_the_queue_to_go_on(experiments_screen: Make) -> None:
    page = form_page(experiments_screen, "queue-held-stopped")
    click_on(page, "queueCard.continueButton")
    until(lambda: queue_calls(page, "proceed"), what="a proceed")
    assert queue_calls(page, "proceed") == [("proceed",)]


def test_clear_asks_first_when_more_than_one_entry_waits(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-held-stopped")
    click_on(page, "queueCard.clearButton")
    until(
        lambda: queue_card(page, "clearDialog").property("opened"),
        what="the question",
    )
    assert queue_calls(page, "clear") == []
    page.screen.click(visible_one(page, "queueCard.clearDialog.confirmButton"))
    until(lambda: queue_calls(page, "clear"), what="a clear")
    assert queue_calls(page, "clear") == [("clear",)]


def test_clear_asked_and_answered_no_leaves_the_queue_alone(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-held-stopped")
    click_on(page, "queueCard.clearButton")
    until(
        lambda: queue_card(page, "clearDialog").property("opened"),
        what="the question",
    )
    page.screen.shown.key(Qt.Key.Key_Escape)
    until(
        lambda: not queue_card(page, "clearDialog").property("opened"),
        what="the question closed",
    )
    assert queue_calls(page, "clear") == []
    until(
        lambda: page.has_focus(queue_card(page, "clearButton")), what="the focus back"
    )


def test_clear_does_not_ask_when_one_entry_waits(experiments_screen: Make) -> None:
    page = form_page(experiments_screen, "queue-held-stopped")
    core_says(page, entries=run_fake.entries(0.3))
    click_on(page, "queueCard.clearButton")
    until(lambda: queue_calls(page, "clear"), what="a clear")
    assert not queue_card(page, "clearDialog").property("opened")


# 4. the series dialog


def series_says(page: PageScreen, series: tuple[tuple[Any, ...], Any]) -> None:
    """The core now reads any series as `series` ((values, problem), as `RunQueue` gives)."""
    page.screen.seams.queues[-1].series_values = (
        lambda request, parameter, text, settle=None: (
            page.screen.seams.queues[-1].calls.append(
                ("series_values", parameter, text)
            )
            or series
        )
    )


def open_series(page: PageScreen) -> None:
    button = page.visible("form.addSeriesButton")
    button.item().forceActiveFocus(Qt.FocusReason.TabFocusReason)
    page.screen.shown.settle()
    page.screen.shown.key(Qt.Key.Key_Return)
    until(
        lambda: page.handle("dialogs.seriesDialog").property("opened"),
        what="the series dialog",
    )
    page.screen.shown.settle()


def type_series(page: PageScreen, text: str) -> None:
    page.screen.shown.key(Qt.Key.Key_A, CTRL)
    page.screen.shown.type(text)
    page.screen.shown.settle()


def preview_text(page: PageScreen) -> str:
    return str(page.handle("dialogs.seriesDialog.previewLine").property("text"))


def add_enabled(page: PageScreen) -> bool:
    return bool(page.handle("dialogs.seriesDialog.submitButton").property("enabled"))


def test_add_a_series_opens_the_dialog_with_the_numeric_parameters_and_the_focus_in_the_values(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen)
    series_says(page, ((), Problem("series-empty")))
    open_series(page)
    assert page.has_focus("dialogs.seriesDialog.valuesField.field")
    combo = page.handle("dialogs.seriesDialog.parameterBox")
    assert combo.property("label") == "Parameter"
    names = [str(m["text"]) for m in combo.property("model").toVariant()]
    assert names and all(isinstance(n, str) for n in names)
    assert not add_enabled(page)


def test_the_click_on_the_button_opens_it_too_and_esc_closes_it_with_the_focus_back(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen)
    screen = page.screen
    press(page, "form.addSeriesButton")
    until(lambda: page.handle("dialogs.seriesDialog").property("opened"), what="open")
    screen.shown.key(Qt.Key.Key_Escape)
    until(
        lambda: not page.handle("dialogs.seriesDialog").property("opened"),
        what="closed",
    )
    until(lambda: page.has_focus("form.addSeriesButton"), what="the focus back")
    assert queue_calls(page, "add_series") == []


def test_one_run_and_more_than_the_preview_shows(experiments_screen: Make) -> None:
    page = form_page(experiments_screen)
    series_says(page, ((0.3,), None))
    open_series(page)
    type_series(page, "0.3")
    assert preview_text(page) == "That makes one run: 0.3"
    series_says(page, ((0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8), None))
    type_series(page, "0.1:0.8:0.1")
    assert preview_text(page).startswith("That makes 8 runs: 0.1, 0.2, 0.3, 0.4, 0.5")
    assert preview_text(page).endswith("…")


@pytest.mark.parametrize(
    ("problem", "words"),
    [
        (
            Problem("series-empty"),
            "Type a list (0.1, 0.2, 0.5) or a range (0.1:0.5:0.1)",
        ),
        (
            Problem("series-not-a-number", {"value": "abc"}),
            "\u201cabc\u201d is not a number",
        ),
        (
            Problem("bad-range", {"text": "1:2"}),
            "A range is three numbers, from:to:step, for example 0.1:0.5:0.1",
        ),
        (
            Problem("series-too-many", {"count": 500}),
            "That makes 500 runs: too many for one series",
        ),
        (
            Problem("series-below-min", {"value": 0.0, "min": 0.001, "unit": "V"}),
            "0 V is below the lowest value, 0.001 V",
        ),
    ],
)
def test_each_problem_of_a_series_is_said_and_keeps_add_off(
    experiments_screen: Make, problem: Problem, words: str
) -> None:
    page = form_page(experiments_screen)
    series_says(page, ((), problem))
    open_series(page)
    type_series(page, "x")
    assert preview_text(page) == words
    assert not add_enabled(page)


def test_add_calls_the_queue_with_the_parameter_and_the_text_then_closes(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen)
    series_says(page, ((0.1, 0.2, 0.3), None))
    open_series(page)
    type_series(page, "0.1:0.3:0.1")
    parameter = page.handle("dialogs.seriesDialog.parameterBox").property(
        "currentValue"
    )
    page.screen.click(page.handle("dialogs.seriesDialog.submitButton"))
    until(lambda: queue_calls(page, "add_series"), what="the series added")
    call = queue_calls(page, "add_series")[0]
    assert (call[2], call[3]) == (parameter, "0.1:0.3:0.1")
    until(
        lambda: not page.handle("dialogs.seriesDialog").property("opened"),
        what="closed",
    )
    until(lambda: page.has_focus("form.addSeriesButton"), what="the focus back")


def test_enter_in_the_values_adds_only_a_good_series(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen)
    series_says(page, ((), Problem("series-empty")))
    open_series(page)
    page.screen.shown.key(Qt.Key.Key_Return)
    page.screen.shown.settle()
    assert queue_calls(page, "add_series") == []
    assert page.handle("dialogs.seriesDialog").property("opened")
    series_says(page, ((0.1, 0.2), None))
    type_series(page, "0.1, 0.2")
    page.screen.shown.key(Qt.Key.Key_Return)
    until(lambda: queue_calls(page, "add_series"), what="the series added")


# 4. hold points in the list (M6.3): rows of their own, H and the menu on a run, the series checkbox


def holds_of(page: PageScreen) -> list[Any]:
    draw(page)
    return slots(page, hold=True)


def focus_hold(page: PageScreen, nth: int) -> None:
    holds_of(page)[nth].item().forceActiveFocus(Qt.FocusReason.TabFocusReason)
    page.screen.shown.settle()
    assert page.has_focus(holds_of(page)[nth])


def test_a_hold_point_is_a_divider_of_its_own_and_does_not_count_as_waiting(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-holds")
    assert len(holds_of(page)) == 2
    assert [r[0] for r in rows(page)] == [1, 2, 3]  # the numbers skip the holds
    assert count_text(page) == "3 waiting"
    for hold in holds_of(page):
        assert str(hold.part("holdLabel").property("text")) == "Hold here"
        assert hold.part("holdLabel").property("color").name() == AMBER
        button = hold.part("removeHoldButton")
        assert button.property("label") == "Remove the hold"
    # the entries come in this order: hold, run, run, hold, run
    kinds = [str(e["kind"]) for e in page.screen.shown.bridges.queue.entries]
    assert kinds == ["hold", "run", "run", "hold", "run"]


def test_the_x_of_a_hold_point_removes_it(experiments_screen: Make) -> None:
    page = form_page(experiments_screen, "queue-holds")
    focus_hold(page, 1)
    page.screen.click(holds_of(page)[1].part("removeHoldButton"))
    until(lambda: queue_calls(page, "remove"), what="a remove")
    assert queue_calls(page, "remove") == [("remove", 11)]


def test_delete_on_a_hold_point_removes_it_and_alt_arrows_move_it(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-holds")
    focus_hold(page, 0)
    page.screen.shown.key(Qt.Key.Key_Delete)
    until(lambda: queue_calls(page, "remove"), what="a remove")
    assert queue_calls(page, "remove") == [("remove", 10)]
    page.screen.shown.key(Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
    page.screen.shown.key(Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    until(lambda: len(queue_calls(page, "move")) == 2, what="two moves")
    assert queue_calls(page, "move") == [("move", 10, 1), ("move", 10, -1)]


def test_h_on_a_run_puts_a_hold_above_it(experiments_screen: Make) -> None:
    page = form_page(experiments_screen, "queue")
    focus_row(page, 2)
    page.screen.shown.key(Qt.Key.Key_H)
    until(lambda: queue_calls(page, "add_hold"), what="a hold")
    assert queue_calls(page, "add_hold") == [("add_hold", 2)]


def test_h_on_a_run_with_a_hold_above_takes_it_away(experiments_screen: Make) -> None:
    page = form_page(experiments_screen, "queue-holds")
    focus_row(page, 3)  # the hold before the third run
    page.screen.shown.key(Qt.Key.Key_H)
    until(lambda: queue_calls(page, "remove"), what="the hold removed")
    assert queue_calls(page, "remove") == [("remove", 11)]
    assert queue_calls(page, "add_hold") == []


def test_the_row_keys_line_says_h_hold_before(experiments_screen: Make) -> None:
    page = form_page(experiments_screen, "queue-idle")
    focus_row(page, 1)
    draw(page)
    keys = row(page, 1).part("keysLine")
    assert keys.property("visible")
    caps = [
        str(c.property("text"))
        for c in row(page, 1).item().findChildren(QObject)
        if c.property("text") == "hold before"
    ]
    assert caps == ["hold before"]


def row_menus(page: PageScreen, position: int) -> list[dict[str, Any]]:
    """The menu of the run at `position` as plain data: {opened, texts}. (It is a child of its
    row; no wrapper is kept past a turn of the event loop.)"""
    return [
        {
            "opened": bool(m.property("opened")),
            "texts": [
                str(i.get("text", ""))
                for i in m.property("items").toVariant()
                if not i.get("separator")
            ],
        }
        for m in [row(page, position).part("rowMenu")]
    ]


def menu_is_open(page: PageScreen, position: int) -> bool:
    return any(m["opened"] for m in row_menus(page, position))


def open_row_menu(page: PageScreen, position: int) -> list[str]:
    """The ⋯ menu of the run at `position`, opened by the Menu key: what it lists."""
    focus_row(page, position)
    page.screen.shown.key(Qt.Key.Key_Menu)
    until(lambda: menu_is_open(page, position), what="the row menu")
    page.screen.shown.settle()
    return next(m["texts"] for m in row_menus(page, position) if m["opened"])


@pytest.mark.parametrize(
    ("downs", "call"),
    [
        (0, ("take", 2)),
        (1, ("add_hold", 2)),
        (2, ("move", 2, -1)),
        (3, ("move", 2, 1)),
        (4, ("remove", 2)),
    ],
)
def test_each_item_of_the_row_menu_asks_the_queue(
    experiments_screen: Make, downs: int, call: tuple[Any, ...]
) -> None:
    page = form_page(experiments_screen, "queue-idle")
    open_row_menu(page, 2)
    for _ in range(downs):
        page.screen.shown.key(Qt.Key.Key_Down)
    page.screen.shown.key(Qt.Key.Key_Return)
    until(lambda: queue_calls(page, call[0]), what=f"{call[0]} asked")
    assert queue_calls(page, call[0]) == [call]


def test_the_more_button_of_a_run_opens_its_menu(experiments_screen: Make) -> None:
    page = form_page(experiments_screen, "queue-idle")
    focus_row(page, 2)
    draw(page)
    page.screen.click(row(page, 2).part("moreButton"))
    until(
        lambda: menu_is_open(page, 2),
        what="the menu opened by the button",
    )


def test_the_series_sheet_has_wait_for_me_between_runs_off_each_time_it_opens(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen)
    series_says(page, ((0.1, 0.2, 0.3), None))
    open_series(page)
    wait = page.handle("dialogs.seriesDialog.waitSwitch")
    assert wait.property("label") == "Wait for me between runs"
    assert wait.property("checked") is False
    page.screen.click(wait)
    until(
        lambda: page.handle("dialogs.seriesDialog.waitSwitch").property("checked"),
        what="on",
    )
    page.screen.shown.key(Qt.Key.Key_Escape)
    until(
        lambda: not page.handle("dialogs.seriesDialog").property("opened"),
        what="closed",
    )
    open_series(page)
    assert page.handle("dialogs.seriesDialog.waitSwitch").property("checked") is False


def test_the_checkbox_goes_to_the_queue_with_the_series(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen)
    series_says(page, ((0.1, 0.2, 0.3), None))
    open_series(page)
    type_series(page, "0.1:0.3:0.1")
    page.screen.click(page.handle("dialogs.seriesDialog.waitSwitch"))
    until(
        lambda: page.handle("dialogs.seriesDialog.waitSwitch").property("checked"),
        what="on",
    )
    page.screen.click(page.handle("dialogs.seriesDialog.submitButton"))
    until(lambda: queue_calls(page, "add_series"), what="the series added")
    assert queue_calls(page, "add_series")[0][4] is True


def test_the_series_sheet_asks_for_the_three_settings_only_over_the_temperature(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen)
    series_says(page, ((0.1, 0.2), None))
    open_series(page)
    type_series(page, "0.1, 0.2")
    fields = ("tolerance", "dwell", "timeout")
    for name in fields:
        assert not page.handle(f"dialogs.seriesDialog.{name}Field").property("visible")
    page.screen.seams.queues[-1].sets_temperature = lambda request, parameter: True
    type_series(page, "0.1, 0.3")
    for name in fields:
        until(
            lambda name=name: page.handle(f"dialogs.seriesDialog.{name}Field").property(
                "visible"
            ),
            what=f"the {name} field",
        )
    texts = [
        page.handle(f"dialogs.seriesDialog.{name}Field").property("text")
        for name in fields
    ]
    assert texts == ["0.1", "60", "1800"]


def test_the_settings_typed_for_the_temperature_go_to_the_queue_with_the_series(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen)
    series_says(page, ((80.0, 120.0), None))
    page.screen.seams.queues[-1].sets_temperature = lambda request, parameter: True
    page.screen.fake.live.fits["TemperatureController"] = [Candidate("cryo:sample")]
    open_series(page)
    type_series(page, "80, 120")
    dialog = page.handle("dialogs.seriesDialog")
    dialog.item().setProperty("controllerPick", "cryo:sample")
    page.screen.shown.bridges.queue.confirmController()
    until(lambda: dialog.property("good"), what="the controller confirmed")
    dwell = page.handle("dialogs.seriesDialog.dwellField.field")
    page.screen.click(dwell)
    type_series(page, "30")
    page.screen.click(page.handle("dialogs.seriesDialog.submitButton"))
    until(lambda: queue_calls(page, "add_series"), what="the series added")
    assert queue_calls(page, "add_series")[0][5] == {
        "tolerance": "0.1",
        "dwell": "30",
        "timeout": "1800",
    }


def test_a_step_waiting_for_the_temperature_is_said_on_the_queue_card(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-idle")
    queue_card(page)
    assert not queue_card(page, "settlingText").shown()
    core_says(
        page,
        entries=waiting_ids(1, 2),
        on=True,
        position=1,
        total=2,
        settling=Problem("settling", {"target": 80.0, "temperature": 79.6}),
    )
    assert text_of(page, "queueCard.settlingText") == "Reaching 80 K: 79.6 K now"


def test_a_queue_held_after_a_run_that_was_not_safe_has_a_red_hold_and_a_plain_continue(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-held-notsafe")
    assert visible_one(page, "queueCard.heldText").property("color").name() == RED
    assert visible_one(page, "queueCard.continueButton").property("variant") == "plain"
    assert visible_one(page, "queueCard.continueButton").property("enabled")


def test_a_queue_held_after_a_run_that_was_not_safe_says_so(
    experiments_screen: Make,
) -> None:
    page = form_page(experiments_screen, "queue-held-notsafe")
    held = text_of(page, "queueCard.heldText")
    assert held.startswith("NOT safe: ")
    assert "smu1 did not answer" in held
    assert "may still be live" in held


@pytest.mark.parametrize(
    "state, button, asked",
    [
        ("queue-idle", "queueCard.runQueueButton", "run"),
        ("queue-held-stopped", "queueCard.continueButton", "proceed"),
    ],
)
def test_space_never_starts_the_queue(
    experiments_screen: Make, state: str, button: str, asked: str
) -> None:
    page = form_page(experiments_screen, state)
    page.screen.focus_on(visible_one(page, button))
    page.screen.shown.key(Qt.Key.Key_Space)
    page.screen.shown.settle()
    assert queue_calls(page, asked) == []
    page.screen.shown.key(Qt.Key.Key_Return)
    until(lambda: queue_calls(page, asked), what="Enter asks")
