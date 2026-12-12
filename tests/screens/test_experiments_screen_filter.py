"""The Experiments section's filter: typing, `/`, Esc, Enter and Down, the empty state, the subtitle,
and how the screen holds up with 150 experiments (timings measured offscreen; each wait is on events)."""

from __future__ import annotations

import re
import time

from nanoapp_core.experiments import Offer
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from tests.bridges_support import until
from tests.experiments_screen_support import ExperimentsScreen, Make, offer
from tests.speed_support import budget

pytest_plugins = (
    "tests.bridges_support",
    "tests.bench_screen_support",
    "tests.experiments_screen_support",
)

FEW = (
    offer("Transfer curve"),
    offer("Resistance over time", roles=(("probe", "SourceMeter"),)),
    offer("Output characteristic"),
    offer("old-tools", version="", problem="Cannot read it."),
)
KINDS = ("Transfer curve", "Output curve", "Resistance", "Noise", "Gate pulses")
MANY = 150
# the typed letter "t" is the start of a word of the name or the plugin only for these
T_KINDS = ("Transfer curve",)
FIRST_LOAD_SECONDS = 1.5
# the first load is wall time, with the window's own work in it: room on top of the machine's allowance
LOAD_ROOM = 3
KEYSTROKE_SECONDS = 0.3


def many(count: int = MANY) -> tuple[Offer, ...]:
    return tuple(
        offer(f"{KINDS[i % len(KINDS)]} {i:03d}", plugin=f"p{i:03d}-{i % len(KINDS)}")
        for i in range(count)
    )


def names(screen: ExperimentsScreen) -> list[str]:
    return [str(one["name"]) for one in screen.experiments.shown]


def subtitle(screen: ExperimentsScreen) -> str:
    return str(screen.one("experimentsHeader").property("subtitle"))


def find_input(screen: ExperimentsScreen) -> str:
    return str(screen.one("experimentsFindInput").property("text"))


def filter_for(screen: ExperimentsScreen, text: str) -> None:
    screen.key(Qt.Key.Key_F3)
    screen.shown.type(text)


def test_f3_focuses_the_field_and_typing_narrows_the_cards(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(FEW)
    assert screen.find("experimentsFindField").property("visible")
    assert screen.one("experimentsFindInput").property("placeholderText") == (
        "Filter experiments"
    )
    screen.key(Qt.Key.Key_F3)
    assert screen.focus_name() == "experimentsFindInput"
    screen.shown.type("res")
    screen.wait(lambda: screen.cards() == 1, "one card left")
    assert names(screen) == ["Resistance over time"]
    assert screen.experiments.filter == "res"
    assert screen.says(0, "experimentName") == "Resistance over time"
    assert "Open Resistance over time" in screen.main_text()


def test_the_subtitle_counts_the_matches_while_filtering(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(FEW)
    filter_for(screen, "o")
    screen.wait(lambda: len(names(screen)) == 3, "the filter applied")
    assert re.fullmatch(r"3 of 4 experiments?(\(s\))?", subtitle(screen))
    screen.key(Qt.Key.Key_Escape)  # clears the field's text
    screen.wait(lambda: screen.cards() == 4, "all the cards")
    assert "of" not in subtitle(screen)


def test_a_filter_that_matches_nothing_says_so_and_a_button_clears_it(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(FEW)
    filter_for(screen, "zzzz")
    screen.wait(lambda: screen.items("experimentsNothingFound"), "the empty state")
    assert screen.prop("experimentsNothingFound", "title") == "No experiment matches"
    assert "zzzz" in screen.prop("experimentsNothingFound", "text")
    assert screen.cards() == 0
    assert screen.find("experimentsFindField").property("visible")
    assert screen.items("pluginsLine")  # Refresh stays
    assert not screen.items("experimentsEmpty") or not screen.one(
        "experimentsEmpty"
    ).property("visible")
    assert screen.focus_name() == "experimentsFindInput"
    screen.shown.click(screen.one("experimentsClearFilter"))
    screen.wait(lambda: screen.cards() == 4, "cleared")
    screen.wait(lambda: screen.focus_name() == "experimentGrid", "the list has focus")
    assert screen.experiments.filter == ""
    assert find_input(screen) == ""


def test_esc_clears_the_filter_first_and_leaves_the_project_next(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(FEW)
    filter_for(screen, "res")
    screen.wait(lambda: screen.cards() == 1, "filtered")
    screen.key(Qt.Key.Key_Down)  # the list
    assert screen.focus_name() == "experimentGrid"
    screen.key(Qt.Key.Key_Escape)  # the filter goes, the project stays
    screen.wait(lambda: screen.cards() == 4, "the whole list again")
    assert screen.experiments.filter == ""
    assert find_input(screen) == ""
    assert screen.focus_name() == "experimentGrid"
    assert screen.section() == "experiments"
    assert screen.shown.bridges.shell.project == "g"
    screen.key(Qt.Key.Key_Escape)  # nothing to clear: back to the overview
    screen.wait(lambda: screen.section() == "overview", "the overview")
    screen.key(Qt.Key.Key_Escape)  # and the project is left
    screen.wait(lambda: screen.shown.bridges.shell.project == "", "the project left")


def test_esc_in_the_field_clears_it_then_a_second_esc_leaves_the_project(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(FEW)
    filter_for(screen, "res")
    screen.wait(lambda: screen.cards() == 1, "filtered")
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: screen.cards() == 4, "cleared")
    assert screen.focus_name() == "experimentsFindInput"
    assert screen.shown.bridges.shell.project == "g"
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: screen.section() == "overview", "the overview")
    screen.key(Qt.Key.Key_Escape)
    screen.wait(lambda: screen.shown.bridges.shell.project == "", "the project left")


def test_enter_and_down_in_the_field_go_to_the_first_match(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(FEW)
    filter_for(screen, "o")
    screen.wait(lambda: screen.cards() == 3, "three left")
    screen.key(Qt.Key.Key_Down)
    assert screen.focus_name() == "experimentGrid"
    screen.key(Qt.Key.Key_F3)
    assert screen.focus_name() == "experimentsFindInput"
    screen.key(Qt.Key.Key_Return)
    assert screen.focus_name() == "experimentGrid"
    assert screen.current() == 0
    assert names(screen)[0] in screen.main_text()


def test_enter_on_a_filtered_card_opens_that_experiment(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(FEW)
    filter_for(screen, "out")
    screen.wait(lambda: screen.cards() == 1, "one left")
    screen.key(Qt.Key.Key_Return)  # to the list
    screen.key(Qt.Key.Key_Return)  # opens
    screen.wait(
        lambda: (
            screen.opened
            == ["output-characteristic:output-characteristic:output-characteristic"]
        ),
        "opened",
    )


def test_the_field_is_in_the_tab_order(experiments_screen: Make) -> None:
    screen = experiments_screen(FEW)
    screen.one("mainButton").forceActiveFocus()
    screen.key(Qt.Key.Key_Tab)
    assert screen.focus_name() == "experimentsFindInput"
    screen.key(Qt.Key.Key_Tab)
    assert screen.focus_name() == "experimentGrid"
    screen.key(Qt.Key.Key_Backtab)
    assert screen.focus_name() == "experimentsFindInput"
    screen.key(Qt.Key.Key_Backtab)
    assert screen.focus_name() == "mainButton"
    # nothing matches: the field, the way to clear, then the folder links and Refresh
    filter_for(screen, "zzzz")
    screen.wait(lambda: screen.items("experimentsNothingFound"), "the empty state")
    screen.key(Qt.Key.Key_Tab)
    assert screen.focus_name() == "experimentsClearFilter"
    screen.key(Qt.Key.Key_Tab)
    assert screen.focus_name() == "pluginFolderLink"
    screen.key(Qt.Key.Key_Backtab)
    assert screen.focus_name() == "experimentsClearFilter"
    screen.key(Qt.Key.Key_Backtab)
    assert screen.focus_name() == "experimentsFindInput"


def test_the_hints_name_the_filter_key(experiments_screen: Make) -> None:
    screen = experiments_screen(FEW)
    labels = [
        h["label"]
        for h in screen.one("experimentsScreen").property("hints").toVariant()
    ]
    assert "filter" in labels


def test_the_filter_clears_when_the_project_is_left(experiments_screen: Make) -> None:
    screen = experiments_screen(FEW)
    filter_for(screen, "res")
    screen.wait(lambda: screen.cards() == 1, "filtered")
    screen.shown.bridges.shell.leaveProject()
    screen.wait(lambda: screen.experiments.filter == "", "the bridge's filter is clear")
    screen.wait(
        lambda: screen.shown.find("experimentsFindInput").property("text") == "",
        "the field is clear",
    )


# --- 150 experiments -------------------------------------------------------------------------


def grid_view(screen: ExperimentsScreen) -> tuple[float, float, float, float]:
    """(card top, card bottom) in the grid's viewport, and the viewport's height, plus contentY."""
    grid = screen.one("experimentGrid").item()
    flick = grid.property("contentItem")
    card = screen.card(int(grid.property("currentIndex"))).item()
    top = card.mapToItem(flick, 0, 0).y()  # in the viewport: the scrolling is in it
    return top, top + card.height(), flick.height(), flick.property("contentY")


def modelled(screen: ExperimentsScreen) -> int:
    """How many cards the grid holds (a property read, cheap; walking the items is not)."""
    return int(screen.one("experimentGrid").property("modelCount"))


def test_a_hundred_and_fifty_experiments_load_and_filter_fast(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(FEW)
    big = many()
    started = time.perf_counter()
    screen.offer_now(big)
    screen.experiments.reload()
    screen.wait(lambda: modelled(screen) == MANY, "150 cards in the grid")
    screen.shown.settle()
    load = time.perf_counter() - started
    assert screen.cards() == MANY  # counted after the clock
    print(f"\n150 cards shown in {load:.3f} s")
    assert load < budget(FIRST_LOAD_SECONDS * LOAD_ROOM)
    assert re.fullmatch(r"150 experiments?(\(s\))? found", subtitle(screen))
    # one keystroke of filter: `shown` and the grid follow. The clock stops when `shown` is told (the
    # QML bindings that feed the grid answered it before: they were connected first); what is left of
    # the key press after that (the text field's own work, the layout) is printed but not limited.
    screen.key(Qt.Key.Key_F3)
    window = screen.shown.window
    told: list[float] = []
    screen.experiments.shownChanged.connect(lambda: told.append(time.perf_counter()))
    updates: list[float] = []
    totals: list[float] = []
    for _ in range(3):
        told.clear()
        started = time.perf_counter()
        QTest.keyPress(window, "t")  # the key that narrows the list, and what it brings
        until(
            lambda: len(screen.experiments.shown) == MANY // len(KINDS),
            what="shown narrowed",
        )
        screen.shown.settle()  # the new cards and their layout
        totals.append(time.perf_counter() - started)
        updates.append(told[0] - started)
        QTest.keyRelease(window, "t")
        # checked after the clock: finding items walks the tree
        assert modelled(screen) == MANY // len(KINDS)
        assert screen.cards() == MANY // len(KINDS)
        assert all(n.startswith(T_KINDS) for n in names(screen))
        started = time.perf_counter()
        told.clear()
        screen.key(Qt.Key.Key_Backspace)
        screen.wait(lambda: modelled(screen) == MANY, "150 cards again")
        print(f"one backspace in {time.perf_counter() - started:.3f} s")
    print(
        "one keystroke updates shown and the grid in "
        + ", ".join(f"{t:.3f}" for t in updates)
        + " s"
    )
    print(
        "one keystroke, key press to settled, in "
        + ", ".join(f"{t:.3f}" for t in totals)
        + " s"
    )
    assert min(updates) < budget(
        KEYSTROKE_SECONDS
    )  # best of three, as the runs list does


def test_end_and_home_and_arrows_keep_the_current_card_in_view(
    experiments_screen: Make,
) -> None:
    screen = experiments_screen(many(), size=(1120, 720))
    screen.wait(lambda: screen.cards() == MANY, "150 cards")
    screen.to_list()
    screen.wait(lambda: screen.current() == 0, "the first card is current")
    top, bottom, height, scrolled = grid_view(screen)
    assert 0 <= top and bottom <= height and scrolled == 0
    screen.key(Qt.Key.Key_End)
    assert screen.current() == MANY - 1

    def last_in_view() -> bool:
        top, bottom, height, _ = grid_view(screen)
        return top >= 0 and bottom <= height

    screen.wait(last_in_view, "the last card is fully in view")
    assert grid_view(screen)[3] > 0
    screen.key(Qt.Key.Key_Home)
    assert screen.current() == 0
    screen.wait(lambda: grid_view(screen)[3] == 0, "the first card is back in view")
    top, bottom, height, _ = grid_view(screen)
    assert top >= 0 and bottom <= height
    # arrows: Down, row after row, never leaves the current card out of the viewport
    columns = screen.columns()
    assert columns >= 1
    for step in range(1, 14):
        screen.key(Qt.Key.Key_Down)
        assert screen.current() == step * columns
        screen.wait(last_in_view, f"card {step * columns} in view going down")
    scrolled_down = grid_view(screen)[3]
    assert scrolled_down > 0
    for step in range(13, 0, -1):
        screen.key(Qt.Key.Key_Up)
        assert screen.current() == (step - 1) * columns
        screen.wait(last_in_view, "in view going up")
    assert grid_view(screen)[3] < scrolled_down


def test_the_slash_and_ctrl_k_do_nothing_here(experiments_screen: Make) -> None:
    screen = experiments_screen(FEW)
    before = screen.focus_name()
    screen.key(Qt.Key.Key_Slash)
    screen.key(Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    assert screen.focus_name() == before != "experimentsFindInput"
    assert not screen.find("finder").property("opened")
