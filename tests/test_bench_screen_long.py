"""Long names, the smallest window, a wide font and live switches on the bench screen (M5 step 7, test 9)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from PySide6.QtCore import QRectF, Qt

from nanoapp import bench_fake
from tests.bench_screen_support import Screen
from tests.bridges_support import until

pytest_plugins = ("tests.bridges_support", "tests.bench_screen_support")

Make = Callable[..., Screen]
LONG = "N" * 60


def long_view() -> Any:
    """Every name 60 characters long: the instruments, the roles, the choices."""
    first = bench_fake.instrument(
        name="A" * 60, channels=("A" * 60 + ":a", "A" * 60 + ":b")
    )
    second = bench_fake.instrument(
        name="B" * 60,
        address="SIM::7",
        state="not reachable",
        reason="R" * 60,
        channels=(),
    )
    choices = (
        bench_fake.Choice("A" * 60 + ":a", "A" * 60, "a", "G" * 60),
        bench_fake.Choice("A" * 60 + ":b", "A" * 60, "b", None),
    )
    roles = (
        bench_fake.role("G" * 60, "A" * 60 + ":a", choices=choices),
        bench_fake.role("D" * 60, None, choices=choices),
    )
    return bench_fake.view(
        instruments=(first, second),
        roles=roles,
        ready=False,
        next="connect",
        waiting=(
            bench_fake.Reason("not-connected", "B" * 60),
            bench_fake.Reason("no-channel"),
        ),
    )


VIEWS = {
    "ready": bench_fake.view,
    "attention": bench_fake.attention_view,
    "empty": bench_fake.empty_view,
    "nodriver": bench_fake.nodriver_view,
    "missing": bench_fake.missing_view,
    "accepted": bench_fake.accepted_view,
    "walking": bench_fake.walking_view,
    "warning": bench_fake.warning_view,
    "problem": bench_fake.problem_view,
    "long": long_view,
}


def ready(make: Make, view: Any, **kwargs: Any) -> Screen:
    screen = make(view, **kwargs)
    until(lambda: screen.bench.active, what="the bench")
    screen.shown.settle()
    return screen


def _clipped(item: Any, rect: QRectF) -> QRectF:
    """`rect` cut by every clipping ancestor of `item`: what is really painted."""
    parent = item.parentItem()
    while parent is not None:
        if parent.clip():
            box = parent.mapRectToScene(QRectF(0, 0, parent.width(), parent.height()))
            rect = rect.intersected(box)
        parent = parent.parentItem()
    return rect


def problems(screen: Screen) -> list[str]:
    """What is wrong with the visible texts: painted outside the window, outside the column, or cut."""
    window = screen.shown.window
    body = screen.shown.find("benchBody")
    found = []
    stack = [window.contentItem()]
    while stack:
        item = stack.pop()
        if not hasattr(item, "childItems"):
            continue
        if (
            not item.isVisible()
            or item.opacity() == 0
            or item.objectName() == "focusRing"
        ):
            continue
        stack.extend(item.childItems())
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
            if (
                item.property("truncated") is not True
                and item.property("contentWidth") > width + 1
            ):
                found.append(f"{name!r}: text wider than its item")
    # whole cards stay inside the body horizontally
    left = body.mapToScene(body.boundingRect().topLeft()).x()
    for name in ("instrumentCard", "channelCard", "addInstrumentCard"):
        for card in screen.items(name):
            rect = card.mapRectToScene(QRectF(0, 0, card.width(), card.height()))
            if rect.left() < left - 1 or rect.right() > left + body.width() + 1:
                found.append(f"{name} outside the body: {rect}")
    return found


@pytest.mark.parametrize("state", list(VIEWS))
def test_the_smallest_window_and_long_names_paint_nothing_outside(
    bench_screen: Make, state: str
) -> None:
    screen = ready(bench_screen, VIEWS[state](), group="G" * 60, person="U" * 60)
    window = screen.shown.window
    window.resize(960, 600)
    screen.shown.wait_until(lambda: window.width() == 960, "the minimum width")
    screen.shown.settle()
    assert problems(screen) == [], state
    assert screen.shown.warnings == []


@pytest.mark.parametrize("state", ["ready", "attention", "long", "missing"])
def test_a_widened_font_paints_nothing_outside(
    bench_screen: Make, widen_font: Callable[[int], None], state: str
) -> None:
    widen_font(130)
    screen = ready(bench_screen, VIEWS[state](), group="G" * 60)
    window = screen.shown.window
    window.resize(960, 600)
    screen.shown.wait_until(lambda: window.width() == 960, "the minimum width")
    screen.shown.settle()
    assert problems(screen) == [], state
    # the frame never leaves the window
    for name in ("sidebar", "benchHeader", "statusLine"):
        item = screen.shown.find(name)
        rect = item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))
        assert 0 <= rect.left() and rect.right() <= window.width() + 1, name
        assert 0 <= rect.top() and rect.bottom() <= window.height() + 1, name


def test_a_long_instrument_name_stays_left_of_the_menu_button(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, long_view())
    screen.shown.window.resize(960, 600)
    screen.shown.settle()
    card = screen.instrument("A" * 60)
    more = next(c for c in _descend(card) if c.objectName() == "moreButton")
    label = next(
        c
        for c in _descend(card)
        if c.property("text") == "A" * 60 and c.property("role") == "card"
    )
    right = label.mapRectToItem(
        card, QRectF(0, 0, label.width(), label.height())
    ).right()
    assert (
        right
        <= more.mapRectToItem(card, QRectF(0, 0, more.width(), more.height())).left()
        + 1
    )


def _descend(item: Any) -> Any:
    stack = [item]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(current.childItems())


def test_overlays_with_long_names_stay_inside_the_window(bench_screen: Make) -> None:
    screen = ready(bench_screen, long_view())
    window = screen.shown.window
    window.resize(960, 600)
    screen.shown.settle()
    screen.ctrl(Qt.Key.Key_I)
    screen.open_sheet("addInstrumentSheet")
    assert problems(screen) == []
    screen.key(Qt.Key.Key_Escape)
    until(
        lambda: not screen.shown.find("addInstrumentSheet").property("visible"),
        what="closing",
    )
    screen.focus_on(screen.shown.find("instrumentGrid"))
    screen.key(Qt.Key.Key_Delete)
    screen.open_sheet("removeInstrumentDialog")
    assert problems(screen) == []
    assert screen.shown.warnings == []


# --- both schemes and both languages switch live in every state ------------------------------------------


@pytest.mark.parametrize("state", list(VIEWS))
def test_scheme_and_language_switch_live_without_losing_the_focus(
    bench_screen: Make, state: str
) -> None:
    screen = ready(bench_screen, VIEWS[state]())
    shown = screen.shown
    until(lambda: shown.focus_item() is not None, what="a focus")
    target = shown.focus_item()
    name = shown.focus_name()
    for scheme in ("dark", "light"):
        shown.find("schemeSwitch").activated.emit(scheme)
        until(lambda scheme=scheme: shown.bridges.shell.scheme == scheme, what=scheme)
        shown.settle()
        assert shown.focus_item() == target, (state, scheme, name)
    shown.find("languageSwitch").activated.emit("it")
    until(lambda: shown.bridges.language.language == "it", what="Italian")
    shown.settle()
    assert shown.focus_item() == target, (state, "it")
    assert screen.prop("zeroButton", "text") == "Uscite a zero"
    assert not screen.prop("benchStatus", "text").startswith(
        ("Ready", "Not ready", "Opening")
    )
    shown.find("languageSwitch").activated.emit("en")
    until(lambda: shown.bridges.language.language == "en", what="English")
    assert shown.focus_item() == target
    assert shown.warnings == []


def test_the_header_status_in_italian_has_real_plurals(bench_screen: Make) -> None:
    base = bench_fake.attention_view()
    third = replace(base.instruments[1], name="smu3", address="SIM::8")
    two = replace(
        base,
        instruments=base.instruments + (third,),
        waiting=(
            bench_fake.Reason("not-connected", "smu2"),
            bench_fake.Reason("not-connected", "smu3"),
        ),
    )
    screen = ready(bench_screen, base)
    assert screen.prop("benchStatus", "text").startswith(
        "Not ready · 1 instrument not reachable"
    )
    screen.show(two)
    assert (
        screen.prop("benchStatus", "text") == "Not ready · 2 instruments not reachable"
    )
    screen.shown.find("languageSwitch").activated.emit("it")
    until(lambda: screen.shown.bridges.language.language == "it", what="Italian")
    screen.shown.settle()
    assert (
        screen.prop("benchStatus", "text")
        == "Non pronto · 2\xa0strumenti non raggiungibili"
    )
    screen.show(base)
    assert screen.prop("benchStatus", "text").startswith(
        "Non pronto · 1\xa0strumento non raggiungibile"
    )
    assert "instrument(s)" not in screen.prop("benchStatus", "text")


@pytest.mark.parametrize("language", ["en", "it"])
def test_the_simulated_switch_lines_up_with_the_other_settings(
    bench_screen: Make, language: str
) -> None:
    screen = ready(bench_screen, bench_fake.view())
    screen.shown.find("languageSwitch").activated.emit(language)
    until(
        lambda: screen.shown.bridges.language.language == language, what="the language"
    )
    screen.ctrl(Qt.Key.Key_Comma)
    screen.open_sheet("settingsSheet")
    screen.shown.settle()

    def right(name: str) -> float:
        item = screen.shown.find(name)
        return item.mapRectToScene(QRectF(0, 0, item.width(), item.height())).right()

    assert abs(right("settingsSimulated") - right("settingsAppearance")) <= 1
