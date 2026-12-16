"""The instruments while a run has the instruments (M6 step 10, K9): what the core would refuse
"in-run" is shown disabled and says so quietly; readings stay live; focus goes to the
instruments' main item only when it sat on a control that disabled."""

from __future__ import annotations

from dataclasses import replace
from typing import Any


from nanoapp_sdk.problem import Problem
from tools.fakes import instruments as instruments_fake
from tests.harness.instruments import InstrumentsScreen, Make, ready
from tests.bridges_support import until

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")

CONTROLS = (
    "wired",
    "limitField",
    "instrumentCard",
    "actionButton",
    "zeroButton",
)


def running(view: Any) -> Any:
    """The same instruments while a run has its instruments, as the core says it."""
    return replace(view, lent=True, ready=False, waiting=(Problem("in-run"),))


def controls(screen: InstrumentsScreen, name: str) -> list[Any]:
    """The shown controls called `name`: the instrument cards, their action buttons, the header's
    zero button, or that part of each role card and list member."""
    if name == "instrumentCard":
        return screen.instrument_cards()
    if name == "actionButton":
        cards = screen.instrument_cards()
        return [h.part(name) for h in cards if h.part(name).shown()]
    if name == "zeroButton":
        return screen.shown_at("header.zeroButton")
    return screen.each(name)


def enabled(screen: InstrumentsScreen) -> dict[str, list[bool]]:
    return {
        name: [bool(h.property("enabled")) for h in controls(screen, name)]
        for name in CONTROLS
    }


def instruments_with_a_gap() -> Any:
    """A lost instrument (a Try again button) beside a connected one: every control on screen."""
    return instruments_fake.attention_view()


def test_every_control_is_disabled_in_a_run_and_enabled_after(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_with_a_gap())
    before = enabled(screen)
    assert all(before[name] for name in CONTROLS), before  # each is on screen
    assert not screen.instrument_tags()
    screen.show(
        running(instruments_with_a_gap()), lambda: screen.instrument_tags(), "words"
    )
    during = enabled(screen)
    for name in CONTROLS:
        assert during[name] and not any(during[name]), (name, during[name])
    assert len(screen.instrument_tags()) == 2  # one per channel card
    assert screen.instrument_tags()[0].property("text") == "In a run"
    screen.show(
        instruments_with_a_gap(), lambda: not screen.instrument_tags(), "no words"
    )
    assert enabled(screen) == before


def test_a_keyboard_enter_on_the_grid_asks_nothing_in_a_run(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    screen.show(running(instruments_fake.view()), lambda: screen.instrument_tags())
    screen.focus_on(screen.handle("instruments.grid"))
    before = len(screen.live.calls)
    from PySide6.QtCore import Qt

    screen.key(Qt.Key.Key_Return)
    screen.key(Qt.Key.Key_Delete)
    screen.shown.settle()
    assert len(screen.live.calls) == before
    assert not screen.handle("popups.dialogs.remove").property("opened")
    until(lambda: True)


def test_the_header_line_says_in_a_run_in_the_run_tone_and_goes_back(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    before = (
        screen.handle("header.status").property("status"),
        screen.handle("header.status").property("text"),
    )
    assert before[1] == "Ready"
    for lent in (
        running(instruments_fake.view()),
        replace(instruments_fake.view(), lent=True),
    ):
        screen.show(lent, lambda: screen.instrument_tags())
        text = screen.handle("header.status").property("text")
        assert text == "In a run", text
        assert screen.handle("header.status").property("status") == "accent"
        screen.show(instruments_fake.view(), lambda: not screen.instrument_tags())
        assert (
            screen.handle("header.status").property("status"),
            screen.handle("header.status").property("text"),
        ) == before


def test_a_locked_card_wears_an_in_a_run_tag_in_its_header(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_with_a_gap())
    assert not screen.instrument_tags()
    screen.show(running(instruments_with_a_gap()), lambda: screen.instrument_tags())
    shown = screen.instrument_cards()
    tags = screen.instrument_tags()
    assert len(tags) == len(shown)
    assert all(t.property("text") == "In a run" for t in tags)
    screen.show(instruments_with_a_gap(), lambda: not screen.instrument_tags())
    assert not screen.instrument_tags()
