"""The leaving sheet in Italian at three window sizes (M6 step 10, K10 c): in its
asking, stopping and stuck states nothing is cut and nothing sticks out of the sheet or
the window."""

from __future__ import annotations

from itertools import combinations

import pytest
from PySide6.QtCore import QRectF

from tests.harness.experiments import ExperimentsScreen, Make
from tests.screens.test_leaving_screen import (
    SHEET,
    going,
    shown_sheet,
    stopping,
    stuck,
    way_escape,
)

pytest_plugins = ("tests.bridges_support", "tests.harness.experiments")

SIZES = [(960, 600), (1120, 700), (1400, 800)]
PARTS = (
    "leavingRun",
    "leavingQueue",
    "leavingQueueOn",
    "leavingState",
    "leavingReason",
    "leavingReading",
    "leavingForceNote",
    "leftRun",
    "leftWorkers",
    "leftInstruments",
    "leftNotSafe",
    "leavingStay",
    "leavingConfirm",
    "leavingForce",
    "leavingClose",
)
BUTTONS = ("leavingStay", "leavingConfirm", "leavingForce", "leavingClose")


def asking(make: Make) -> ExperimentsScreen:
    screen = going(make, "queue")  # a run and entries waiting: the longest question
    way_escape(screen)
    shown_sheet(screen)
    return screen


def stopped(make: Make) -> ExperimentsScreen:
    return stopping(make, "queue")[0]


def stuck_screen(make: Make) -> ExperimentsScreen:
    return stuck(make)[0]


def draw(screen: ExperimentsScreen) -> None:
    for _ in range(3):
        screen.shown.window.grabWindow()
        screen.shown.settle()


def italian_at(screen: ExperimentsScreen, size: tuple[int, int]) -> None:
    shown = screen.shown
    shown.window.resize(*size)
    shown.wait_until(lambda: shown.window.width() == size[0], "the size")
    if shown.bridges.language.snapshot["language"] != "it":
        shown.find("languageSwitch").activated.emit("it")
        shown.wait_until(
            lambda: shown.bridges.language.snapshot["language"] == "it", "Italian"
        )
    draw(screen)


def rect(handle: object) -> QRectF:
    item = handle.item()  # type: ignore[attr-defined]
    return QRectF(item.mapRectToScene(QRectF(0, 0, item.width(), item.height())))


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("make_state", [asking, stopped, stuck_screen])
def test_the_leaving_sheet_fits_in_italian(
    experiments_screen: Make,
    make_state: object,
    size: tuple[int, int],
) -> None:
    screen = make_state(experiments_screen)  # type: ignore[operator]
    italian_at(screen, size)
    assert screen.shown.bridges.language.snapshot["language"] == "it"
    dialog = screen.find(SHEET)
    assert dialog.property("opened") is True
    box = QRectF(*(float(dialog.property(p)) for p in ("x", "y", "width", "height")))
    window = QRectF(0, 0, size[0], size[1])
    assert window.adjusted(-1, -1, 1, 1).contains(box), (box, window)
    parts: dict[str, QRectF] = {}
    for name in PARTS:
        for number, handle in enumerate(screen.items(name)):
            item = handle.item() if hasattr(handle, "item") else handle
            if not item.isVisible():
                continue
            assert item.property("truncated") in (False, None), name
            parts[f"{name}{number}"] = rect(handle)
            if name in BUTTONS:
                assert item.property("implicitWidth") <= item.width() + 2, name
    assert parts, "the sheet shows nothing"
    for name, part in parts.items():
        assert box.adjusted(-1, -1, 1, 1).contains(part), (name, part, box)
    for (a, one), (b, two) in combinations(parts.items(), 2):
        assert not one.adjusted(1, 1, -1, -1).intersects(two), (a, one, b, two)
