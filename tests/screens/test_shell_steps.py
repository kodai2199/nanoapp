"""The shell's steps (M8.2 part E, R1 and R11): the sidebar's three steps (icon, name, purpose), and the
fold to the three icons below 1,100 px. Tested at the three designed sizes: nothing clipped at 1024 x 768,
nothing stretched at 2560 x 1440."""

from __future__ import annotations

from typing import Any

import pytest
from PySide6.QtCore import Qt

from tests.harness.experiments import ExperimentsScreen, Make
from tests.screens.test_screens import box

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)

SIZES = [(1024, 768), (1280, 800), (2560, 1440)]
STEPS = [
    ("instrumentsRow", "cable", "Instruments", "What is connected"),
    ("experimentsRow", "flask-conical", "Experiments", "Set up and measure"),
    ("runsRow", "list", "Runs", "Results and notes"),
]
ITALIAN = {
    "instrumentsRow": ("Strumenti", "Cosa è collegato"),
    "experimentsRow": ("Esperimenti", "Imposta e misura"),
    "runsRow": ("Misure", "Risultati e note"),
}
FOLD_BELOW = 1100


def shell(make: Make, size: tuple[int, int]) -> ExperimentsScreen:
    screen = make(size=size, section="instruments")
    screen.shown.window.grabWindow()
    screen.settle()
    return screen


def folded(size: tuple[int, int]) -> bool:
    return size[0] < FOLD_BELOW


@pytest.mark.parametrize("size", SIZES)
def test_the_sidebar_shows_the_three_steps_with_their_icon_and_purpose(
    experiments_screen: Make, size: tuple[int, int]
) -> None:
    screen = shell(experiments_screen, size)
    for name, icon, title, purpose in STEPS:
        row = screen.find(name)
        assert (row.property("iconName"), row.property("title")) == (icon, title)
        assert row.property("subtitle") == purpose
        assert row.property("folded") == folded(size)


def test_the_steps_are_in_italian_too(experiments_screen: Make) -> None:
    screen = shell(experiments_screen, (1280, 800))
    screen.find("languageSwitch").activated.emit("it")
    screen.wait(lambda: screen.shown.bridges.language.language == "it", "Italian")
    for name, (title, purpose) in ITALIAN.items():
        row = screen.find(name)
        assert (row.property("title"), row.property("subtitle")) == (title, purpose)


@pytest.mark.parametrize("size", SIZES)
def test_the_sidebar_folds_below_1100_and_keeps_its_width_above(
    experiments_screen: Make, size: tuple[int, int]
) -> None:
    screen = shell(experiments_screen, size)
    sidebar = screen.find("sidebar")
    assert sidebar.property("width") == (84 if folded(size) else 232)


def test_the_sidebar_folds_and_opens_as_the_window_is_resized(
    experiments_screen: Make,
) -> None:
    screen = shell(experiments_screen, (1280, 800))
    sidebar = screen.find("sidebar")
    for width, wide in [(1099, 84), (1100, 232), (1024, 84)]:
        screen.shown.window.resize(width, 768)
        screen.shown.wait_until(
            lambda w=width: screen.shown.window.width() == w, "the width"
        )
        screen.shown.window.grabWindow()
        screen.settle()
        assert sidebar.property("width") == wide, width


@pytest.mark.parametrize("size", SIZES)
def test_no_row_of_the_sidebar_is_clipped_or_overlaps_the_content(
    experiments_screen: Make, size: tuple[int, int]
) -> None:
    screen = shell(experiments_screen, size)
    side = box(screen.find("sidebar").item())
    for name in (
        "backRow",
        "instrumentsRow",
        "experimentsRow",
        "runsRow",
        "settingsRow",
    ):
        x, y, w, h = box(screen.find(name).item())
        assert side[0] <= x and x + w <= side[0] + side[2], name
        assert y + h <= side[1] + side[3], name
    for name in ("languageSwitch", "schemeSwitch"):
        x, y, w, h = box(screen.find(name).item())
        assert side[0] <= x and x + w <= side[0] + side[2], name
        assert y + h <= side[1] + side[3], name
    content = screen.find("instrumentsScreen")
    assert box(content.item())[0] >= side[0] + side[2]


def test_a_folded_step_says_its_name_and_purpose_in_its_tooltip(
    experiments_screen: Make,
) -> None:
    screen = shell(experiments_screen, (1024, 768))
    for name, _, title, purpose in STEPS:
        row = screen.find(name)
        assert row.property("tipText") == f"{title} · {purpose}"


def test_the_folded_steps_are_still_reached_by_the_keyboard(
    experiments_screen: Make,
) -> None:
    screen = shell(experiments_screen, (1024, 768))
    screen.find("instrumentsRow").item().forceActiveFocus(Qt.FocusReason.TabFocusReason)
    screen.settle()
    names = []
    for _ in range(3):
        names.append(screen.shown.focus_name())
        screen.shown.key(Qt.Key.Key_Down)
    assert names[:3] == ["instrumentsRow", "experimentsRow", "runsRow"]
    screen.shown.key(Qt.Key.Key_Return)
    screen.wait(
        lambda: screen.shown.bridges.shell.section == "runs", "the Runs section"
    )


@pytest.mark.parametrize("size", SIZES)
def test_the_content_keeps_the_room_the_sidebar_leaves(
    experiments_screen: Make, size: tuple[int, int]
) -> None:
    screen = shell(experiments_screen, size)
    side = screen.find("sidebar").property("width")
    content: Any = screen.find("instrumentsScreen")
    assert content.property("width") == size[0] - side
