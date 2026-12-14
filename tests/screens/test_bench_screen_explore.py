"""What the exploratory test of the bench found, on the screen (M5, explore fixes): zeroing can always be left
and says how long it takes, one address per instrument, the words the window owes, banners that go with
their cause, fields that empty, restore, never hide a bound channel or a reading, a reopened bench closes
its sheets.

Items are found through the `BenchScreen` handles; nothing here keeps a wrapper across a wait, key or click.
"""

from __future__ import annotations

import threading
from typing import Any

import pytest
from nanoapp_core.errors import Refused
from PySide6.QtCore import Qt

from tools.fakes import bench as bench_fake
from tests.harness.bench import BenchScreen, Make, open_add, ready
from tests.harness.screen import fits
from tests.harness.items import Handle
from tests.bridges_support import until
from tests.screens.test_bench_screen_leave import (
    at_the_projects,
    sheet,
)
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support", "tests.harness.bench")


def calls(screen: BenchScreen, name: str) -> list[tuple[Any, ...]]:
    return [c for c in screen.live.calls if c[0] == name]


def switch(screen: BenchScreen, language: str) -> None:
    screen.handle("shell.nav.languageSwitch").activated.emit(language)
    until(lambda: screen.shown.bridges.language.language == language, what="language")
    screen.shown.settle()


def banner(screen: BenchScreen) -> bool:
    return screen.handle("banners.messageBanner").shown()


def set_field(screen: BenchScreen, role: str = "gate") -> Handle:
    return screen.card(role).part("setField")


# --- A.3: zeroing can be left, and says how long it takes ----------------------------------------------


def zeroing(make: Make, seconds: float = 12.0) -> tuple[BenchScreen, threading.Event]:
    gate = threading.Event()

    def setup(live: Any) -> None:
        live.zero_gate = gate
        live.zero_seconds = seconds

    screen = make(bench_fake.view(), setup=setup)
    until(lambda: screen.bench.active, what="the bench")
    screen.shown.settle()
    screen.to_overview()
    screen.key(Qt.Key.Key_Escape)
    until(lambda: screen.bench.closing, what="closing")
    until(lambda: ("zero",) in screen.live.calls, what="the zero started")
    screen.live.fire("zero")  # what the core says when a zero begins
    until(lambda: screen.bench.zeroing, what="the zero in the view")
    screen.open_at("popups.zeroing")
    screen.wait(screen.handle("popups.zeroing.zeroEstimate").shown, "the estimate")
    return screen, gate


def test_the_zeroing_sheet_says_how_long_and_offers_stay_at_once(
    bench_screen: Make,
) -> None:
    screen, gate = zeroing(bench_screen)
    try:
        assert screen.bench.zeroRemaining == 12
        assert (
            screen.handle("popups.zeroing.zeroEstimate").property("text")
            == "about 12 s"
        )
        assert screen.handle("popups.zeroing.stayButton").property("text") == "Stay"
        assert not screen.handle(
            "popups.zeroing.leaveButton"
        ).shown()  # not before 10 s
        assert not screen.handle("popups.zeroing.retryButton").shown()
        assert screen.handle("popups.zeroing").property("lateAfter") == 10000
        assert "keep going to zero" in screen.handle(
            "popups.zeroing.waitingExplanation"
        ).property("text")
        until(
            lambda: screen.focus_name() == "stayButton",
            what="the focus on Stay",
        )
        screen.key(Qt.Key.Key_Escape)  # still cannot be dismissed
        assert sheet(screen).property("opened") is True and screen.bench.closing
    finally:
        gate.set()


def test_leave_anyway_comes_after_the_wait_and_leaves_the_project(
    bench_screen: Make,
) -> None:
    screen, gate = zeroing(bench_screen)
    try:
        screen.handle("popups.zeroing").setProperty(
            "lateAfter", 1
        )  # the 10 s, made short
        screen.wait(
            lambda: screen.handle("popups.zeroing.leaveButton").shown(), "Leave anyway"
        )
        screen.shown.settle()  # the button is laid out where it is clicked
        assert (
            screen.handle("popups.zeroing.leaveButton").property("text")
            == "Leave anyway"
        )
        assert (
            screen.handle("popups.zeroing.leaveButton").property("variant") == "danger"
        )
        assert "taking long" in screen.handle(
            "popups.zeroing.waitingExplanation"
        ).property("text")
        screen.shown.click(screen.handle("popups.zeroing.leaveButton"))
        until(lambda: at_the_projects(screen), what="the projects")
        until(lambda: not sheet(screen).property("visible"), what="the sheet closing")
        assert screen.live.closed.is_set()
        assert screen.shown.warnings == []
    finally:
        gate.set()


def test_stay_goes_back_to_the_bench_where_the_zero_goes_on(
    bench_screen: Make,
) -> None:
    screen, gate = zeroing(bench_screen)
    try:
        screen.shown.click(screen.handle("popups.zeroing.stayButton"))
        until(lambda: not sheet(screen).property("visible"), what="the sheet closing")
        screen.to_bench()
        assert not screen.bench.closing and screen.bench.active
        assert not at_the_projects(screen) and count_close(screen) == 0
        assert screen.bench.zeroing and screen.bench.zeroRemaining == 12
        assert (
            screen.handle("header.zeroButton").property("text")
            == "All outputs to 0 V · about 12 s"
        )
        assert screen.handle("header.zeroButton").property("enabled") is False
        gate.set()
        until(lambda: not screen.bench.zeroing, what="the zero ending")
        assert (
            screen.handle("header.zeroButton").property("text") == "All outputs to 0 V"
        )
        assert screen.shown.warnings == []
    finally:
        gate.set()


def count_close(screen: BenchScreen) -> int:
    return len(calls(screen, "close"))


# --- B: one address, one instrument --------------------------------------------------------------------


# --- C1: never a plain "Ready" while a channel is away from zero ---------------------------------------


def test_the_header_and_the_status_line_say_which_channel_is_away_and_where(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.view())
    assert screen.handle("header.status").property("text") == "Ready · limits set"
    assert screen.handle("header.status").property("status") == "ok"
    screen.show(bench_fake.away_view())
    assert (
        screen.handle("header.status").property("text")
        == "Ready · gate at 2.000 V · limits set"
    )
    assert screen.handle("header.status").property("status") == "warn"
    assert ("warn", "gate at 2.000 V") in screen.entries()
    both = bench_fake.view(
        roles=(
            bench_fake.role("gate", "smu1:a", output=2.0),
            bench_fake.role("drain", "smu1:b", output=1.0),
        )
    )
    screen.show(both)
    assert (
        screen.handle("header.status")
        .property("text")
        .startswith("Ready · gate at 2.000 V, drain at 1.000 V · ")
    )
    screen.show(bench_fake.view())  # back at zero: plain again
    assert screen.handle("header.status").property("status") == "ok"
    assert all("at " not in text for _status, text in screen.entries())


# --- C2: an instrument that is back with an output up ---------------------------------------------------


def test_the_banner_for_an_instrument_that_is_back_says_what_to_do_and_offers_it(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.not_safe_view())
    assert "is back" not in screen.handle("banners.notSafeMessage").property("text")
    assert (
        screen.handle("banners.notSafeMessage.actionButton").property("text")
        == "Try again"
    )
    screen.show(bench_fake.back_view())
    assert (
        screen.handle("banners.notSafeMessage").property("text")
        == "smu1 is back. Bring outputs to zero to clear this."
    )
    assert (
        screen.handle("banners.notSafeMessage.actionButton").property("text")
        == "All outputs to 0 V"
    )
    screen.shown.click(screen.handle("banners.notSafeMessage.actionButton"))
    until(lambda: ("zero",) in screen.live.calls, what="the zero")
    screen.show(bench_fake.view())  # the zero succeeded: it clears
    assert not screen.handle("banners.notSafeMessage").shown()


# --- C3: one word per state -----------------------------------------------------------------------------


# --- C4: the refusal banner ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("code", "facts", "start", "end"),
    [
        ("busy", {"name": "gate"}, bench_fake.walking_view, bench_fake.view),
        ("output-not-zero", {}, bench_fake.away_view, bench_fake.view),
    ],
)
def test_the_banner_goes_when_the_thing_it_waits_for_is_over(
    bench_screen: Make, code: str, facts: dict[str, Any], start: Any, end: Any
) -> None:
    screen = ready(bench_screen, start())
    screen.live.refuse["disconnect"] = Refused(Problem(code, facts))
    screen.bench.disconnectInstrument("smu1")
    until(lambda: banner(screen), what="the banner")
    screen.show(end())
    until(lambda: not banner(screen), what="the banner to go with its cause")


# --- D1: "Set to" is empty once the channel is on its way ------------------------------------------------


# --- D2: Esc in a limit field with a refused edit --------------------------------------------------------


# --- D3: a bound channel is always visible, however long the name --------------------------------------


WORDS = {"en": "channel a", "it": "canale a"}


@pytest.mark.parametrize("language", ["en", "it"])
def test_a_forty_character_name_elides_in_the_middle_and_keeps_the_channel_whole(
    bench_screen: Make, language: str
) -> None:
    screen = ready(bench_screen)
    switch(screen, language)
    name = "n" * 40
    owners = {f"{name}:a": "gate", f"{name}:b": "drain"}
    roles = tuple(
        bench_fake.role(
            role, f"{name}:{letter}", choices=bench_fake.choices_of(role, owners)
        )
        for role, letter in (("gate", "a"), ("drain", "b"))
    )
    screen.show(
        bench_fake.view(instruments=(bench_fake.instrument(name=name),), roles=roles)
    )
    for role, letter in (("gate", "a"), ("drain", "b")):
        box = screen.card(role).part("choice")
        screen.shown.wait_until(
            lambda: box.exists() and box.property("displayText") != "", f"{role}'s box"
        )
        lead = screen.card(role).named_below("choiceLead")
        rest = screen.card(role).named_below("choiceRest")
        assert lead.property("text").startswith("n")
        assert lead.property("truncated") is True
        assert WORDS[language][:-1] + letter in rest.property("text")
        assert rest.property("truncated") is False and fits(rest), role


# --- D4: the readings never elide ----------------------------------------------------------------------


# --- D5: a reopened bench closes its sheets ----------------------------------------------------------------


def in_the_bench(screen: BenchScreen) -> bool:
    item = screen.shown.focus_item()
    return item is not None and screen.handle("").contains(item)


def test_turning_simulated_instruments_off_closes_the_add_sheet_first(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    open_add(screen)
    assert screen.handle("popups.addSheet").property("opened") is True
    screen.shown.bridges.settings.setShowSimulated(False)
    until(
        lambda: not screen.handle("popups.addSheet").property("visible"),
        what="the sheet closed",
    )
    screen.wait(lambda: in_the_bench(screen), "the focus on the bench")
    assert screen.shown.warnings == []


# --- the words of the two reasons a close can fail ------------------------------------------------------


def test_the_set_field_is_empty_after_a_stop(bench_screen: Make) -> None:
    screen = ready(bench_screen, bench_fake.walking_view())
    screen.type_into(set_field(screen), "3")
    assert set_field(screen).property("text") == "3"
    screen.shown.click(screen.each("setButton")[0])  # Stop
    until(lambda: ("stop", "gate") in screen.live.calls, what="Stop")
    assert set_field(screen).property("text") == ""


def test_the_set_field_is_empty_after_outputs_to_zero(bench_screen: Make) -> None:
    screen = ready(bench_screen, bench_fake.away_view())
    screen.type_into(set_field(screen), "3")
    screen.type_into(set_field(screen, "drain"), "4")
    screen.shown.click(screen.handle("header.zeroButton"))
    until(lambda: ("zero",) in screen.live.calls, what="the zero")
    until(
        lambda: (
            set_field(screen).property("text") == ""
            and set_field(screen, "drain").property("text") == ""
        ),
        what="both fields emptied",
    )
