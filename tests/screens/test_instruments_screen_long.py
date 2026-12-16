"""Long names, the smallest window, a wide font and live switches on the instruments screen (M5 step 7, test 9)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from nanoapp_sdk.problem import Problem
from PySide6.QtCore import QRectF, Qt

from tools.fakes import instruments as instruments_fake
from tests.harness.instruments import InstrumentsScreen, Make, ready
from tests.harness.screen import overflows
from tests.bridges_support import until
from tests.harness.items import ancestors, walk

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")


def long_view() -> Any:
    """Every name 60 characters long: the instruments, the roles, the choices."""
    first = instruments_fake.instrument(
        name="A" * 60, channels=("A" * 60 + ":a", "A" * 60 + ":b")
    )
    second = instruments_fake.instrument(
        name="B" * 60,
        address="SIM::7",
        state="not reachable",
        reason=Problem("error", {"detail": "R" * 60}),
        channels=(),
    )
    choices = (
        instruments_fake.Choice("A" * 60 + ":a", "A" * 60, "a", "G" * 60),
        instruments_fake.Choice("A" * 60 + ":b", "A" * 60, "b", None),
    )
    roles = (
        instruments_fake.role("G" * 60, "A" * 60 + ":a", choices=choices),
        instruments_fake.role("D" * 60, None, choices=choices),
    )
    return instruments_fake.view(
        instruments=(first, second),
        roles=roles,
        ready=False,
        next="connect",
        waiting=(
            Problem("not-connected", {"instrument": "B" * 60}),
            Problem("no-channel"),
        ),
    )


VIEWS = {
    **instruments_fake.STATES,
    "long": long_view,
}  # every state of the screen, and long names


def _clipped(item: Any, rect: QRectF) -> QRectF:
    """`rect` cut by every clipping ancestor of `item`: what is really painted."""
    for parent in list(ancestors(item, "the clipping ancestors"))[1:]:
        if parent.clip():
            box = parent.mapRectToScene(QRectF(0, 0, parent.width(), parent.height()))
            rect = rect.intersected(box)
    return rect


def _unseen(item: Any) -> bool:
    """Hidden, transparent, or the focus ring (meant to sit just outside its control)."""
    return (
        not item.isVisible() or item.opacity() == 0 or item.objectName() == "focusRing"
    )


def problems(screen: InstrumentsScreen) -> list[str]:
    """What is wrong with the visible texts: painted outside the window, outside the column, or cut."""
    window = screen.shown.window
    body = screen.handle("body")
    found = []
    for item in walk(window.contentItem(), "the visible texts", prune=_unseen):
        width, height = item.width(), item.height()
        if width <= 0 or height <= 0:
            continue
        rect = _clipped(item, item.mapRectToScene(QRectF(0, 0, width, height)))
        text = item.property("text")
        shown = (
            isinstance(text, str)
            and text != ""
            and item.property("contentWidth") is not None
        )
        if shown:
            name = text[:14]
            if rect.left() < -1 or rect.right() > window.width() + 1:
                found.append(f"{name!r} outside the window: {rect}")
            if overflows(item):
                found.append(f"{name!r}: text wider than its item")
    # whole cards stay inside the body horizontally
    left = body.mapToScene(body.boundingRect().topLeft()).x()
    cards = {
        "instrumentCard": screen.instrument_cards(),
        "channelRow": screen.rows(),
        "emptyCard": screen.shown_at("instruments.emptyCard"),
    }
    for name, found_cards in cards.items():
        for card in found_cards:
            rect = card.mapRectToScene(QRectF(0, 0, card.width(), card.height()))
            if rect.left() < left - 1 or rect.right() > left + body.width() + 1:
                found.append(f"{name} outside the body: {rect}")
    return found


@pytest.mark.parametrize("state", list(VIEWS))
def test_the_smallest_window_and_long_names_paint_nothing_outside(
    instruments_screen: Make, state: str
) -> None:
    screen = ready(
        instruments_screen, VIEWS[state](), project="G" * 60, person="U" * 60
    )
    window = screen.shown.window
    window.resize(960, 600)
    screen.shown.wait_until(lambda: window.width() == 960, "the minimum width")
    screen.shown.settle()
    assert problems(screen) == [], state
    assert screen.shown.warnings == []


@pytest.mark.parametrize("state", ["ready", "attention", "long", "missing"])
def test_a_widened_font_paints_nothing_outside(
    instruments_screen: Make, widen_font: Callable[[int], None], state: str
) -> None:
    widen_font(130)
    screen = ready(instruments_screen, VIEWS[state](), project="G" * 60)
    window = screen.shown.window
    window.resize(960, 600)
    screen.shown.wait_until(lambda: window.width() == 960, "the minimum width")
    screen.shown.settle()
    assert problems(screen) == [], state
    # the frame never leaves the window
    for name in ("shell.nav", "header", "shell.statusLine"):
        item = screen.handle(name)
        rect = item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))
        assert 0 <= rect.left() and rect.right() <= window.width() + 1, name
        assert 0 <= rect.top() and rect.bottom() <= window.height() + 1, name


def test_overlays_with_long_names_stay_inside_the_window(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, long_view())
    window = screen.shown.window
    window.resize(960, 600)
    screen.shown.settle()
    screen.ctrl(Qt.Key.Key_I)
    screen.open_at("popups.addSheet")
    assert problems(screen) == []
    screen.key(Qt.Key.Key_Escape)
    until(
        lambda: not screen.handle("popups.addSheet").property("visible"),
        what="closing",
    )
    screen.focus_on(screen.handle("instruments.grid"))
    screen.key(Qt.Key.Key_Delete)
    screen.open_at("popups.dialogs.remove")
    assert problems(screen) == []
    assert screen.shown.warnings == []


# --- both schemes and both languages switch live in every state ------------------------------------------


@pytest.mark.parametrize("state", list(VIEWS))
def test_scheme_and_language_switch_live_without_losing_the_focus(
    instruments_screen: Make, state: str
) -> None:
    screen = ready(instruments_screen, VIEWS[state]())
    shown = screen.shown
    until(lambda: shown.focus_item() is not None, what="a focus")
    target = shown.focus_item()
    name = shown.focus_name()
    for scheme in ("dark", "light"):
        screen.handle("shell.nav.schemeSwitch").activated.emit(scheme)
        until(lambda scheme=scheme: shown.bridges.shell.scheme == scheme, what=scheme)
        shown.settle()
        assert shown.focus_item() == target, (state, scheme, name)
    screen.handle("shell.nav.languageSwitch").activated.emit("it")
    until(lambda: shown.bridges.language.language == "it", what="Italian")
    shown.settle()
    assert shown.focus_item() == target, (state, "it")
    assert (
        screen.handle("header.zeroButton").property("text") == "Tutte le uscite a 0 V"
    )
    assert (
        not screen.handle("header.status")
        .property("text")
        .startswith(("Ready", "Not ready", "Opening"))
    )
    screen.handle("shell.nav.languageSwitch").activated.emit("en")
    until(lambda: shown.bridges.language.language == "en", what="English")
    assert shown.focus_item() == target
    assert shown.warnings == []
