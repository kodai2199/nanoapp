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
from nanoapp_core.live.views import LimitView, NotSafe, ZeroView
from PySide6.QtCore import Qt

from tools.fakes import bench as bench_fake
from tests.harness.bench import BenchScreen, Make, open_add, ready
from tests.harness.screen import accessible, fits
from tests.bridges_support import act, until
from tests.harness.items import Handle, walk
from tests.screens.test_bench_screen_instruments import open_menu, pick
from tests.screens.test_bench_screen_leave import (
    at_the_projects,
    gated,
    rows,
    sheet,
    stuck,
)
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support", "tests.harness.bench")

MIN_WIDTH = 960  # Theme.windowMinWidth


def calls(screen: BenchScreen, name: str) -> list[tuple[Any, ...]]:
    return [c for c in screen.live.calls if c[0] == name]


def switch(screen: BenchScreen, language: str) -> None:
    screen.handle("shell.nav.languageSwitch").activated.emit(language)
    until(
        lambda: screen.shown.bridges.language.snapshot["language"] == language,
        what="language",
    )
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


def test_outputs_to_zero_on_the_bench_shows_the_estimate_while_it_runs(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.away_view())
    assert screen.handle("header.zeroButton").property("text") == "All outputs to 0 V"
    running = bench_fake.view(zero=ZeroView("running", remaining_seconds=11.2))
    screen.show(running, until_=lambda: screen.bench.zeroRemaining == 12)
    assert (
        screen.handle("header.zeroButton").property("text")
        == "All outputs to 0 V · about 12 s"
    )
    screen.show(bench_fake.view())
    assert screen.handle("header.zeroButton").property("text") == "All outputs to 0 V"


def test_a_walking_channel_says_how_long_it_still_takes(bench_screen: Make) -> None:
    screen = ready(bench_screen, bench_fake.walking_view())
    lines = [x.property("text") for x in screen.each("liveLine")]
    assert lines[0] == "going to 2 V · about 4 s"
    screen.show(bench_fake.away_view())
    assert [x.property("text") for x in screen.each("liveLine")][0] == "set to 2.000 V"


def test_the_new_words_of_the_sheet_and_the_banner_are_in_italian(
    bench_screen: Make,
) -> None:
    screen, gate = zeroing(bench_screen)
    try:
        switch(screen, "it")
        assert (
            screen.handle("popups.zeroing.zeroEstimate").property("text")
            == "circa 12 s"
        )
        assert screen.handle("popups.zeroing.stayButton").property("text") == "Resta"
        screen.shown.click(screen.handle("popups.zeroing.stayButton"))
        until(lambda: not sheet(screen).property("visible"), what="the sheet closing")
        screen.to_bench()
        screen.show(bench_fake.back_view())
        assert (
            screen.handle("banners.notSafeMessage").property("text")
            == "smu1 è di nuovo qui. Portare le uscite a zero per toglierlo."
        )
    finally:
        gate.set()


# --- B: one address, one instrument --------------------------------------------------------------------


def test_the_add_sheet_says_in_place_that_the_address_is_taken(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.add_view())
    open_add(screen)
    screen.live.refuse["add_instrument"] = Refused(
        Problem("address-in-use", {"instrument": "smu1"})
    )
    screen.type_into(screen.visible("popups.addSheet.addressField"), "SIM::1")
    screen.key(Qt.Key.Key_Return)
    until(
        lambda: (
            screen.handle("popups.addSheet.addressField").property("errorText") != ""
        ),
        what="the refusal in the sheet",
    )
    assert (
        screen.handle("popups.addSheet.addressField").property("errorText")
        == "smu1 is already at this address."
    )
    assert screen.handle("popups.addSheet").property("opened") is True
    assert not screen.handle("banners.messageBanner").shown()
    screen.type_into(
        screen.visible("popups.addSheet.addressField"), "SIM::7"
    )  # typing clears it
    assert screen.handle("popups.addSheet.addressField").property("errorText") == ""


def test_the_change_address_dialog_says_in_place_that_the_address_is_taken(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    open_menu(screen, "smu1")
    pick(screen, 2)
    dialog = screen.open_at("popups.dialogs.address")
    screen.live.refuse["set_address"] = Refused(
        Problem("address-in-use", {"instrument": "smu2"})
    )
    screen.type_into(dialog.part("field"), "SIM::2", replace=True)
    screen.key(Qt.Key.Key_Return)
    until(lambda: dialog.property("error") != "", what="the refusal")
    assert dialog.property("error") == "smu2 is already at this address."
    assert dialog.property("opened") is True
    assert not screen.handle("banners.messageBanner").shown()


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


REASON = "the worker process exited with code 1 while it read the gate channel"


def test_a_silent_instrument_is_not_responding_everywhere_with_its_reason_whole(
    bench_screen: Make,
) -> None:
    lost = bench_fake.instrument(
        state="not responding",
        reason=Problem("error", {"detail": REASON}),
        channels=(),
    )
    view = bench_fake.view(
        instruments=(lost,),
        ready=False,
        next="connect",
        waiting=(Problem("not-connected", {"instrument": "smu1"}),),
    )
    screen = ready(bench_screen, view)
    assert "not responding" in screen.handle("header.status").property("text")
    assert "not reachable" not in screen.handle("header.status").property("text")
    (_status, entry) = screen.entries()[0]
    assert entry.startswith("smu1 not responding")
    card = screen.instrument("smu1")
    assert card.property("statusText") == f"Not responding: {REASON}"
    assert REASON in card.object_below("instrumentStatusTip").property("text")
    assert REASON in accessible(card, "Description")
    header = screen.handle("header.status")
    assert header.object_below("stateDotTip").property("text") == header.property(
        "text"
    )


def test_an_unreachable_instrument_is_not_reachable_everywhere(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.needs_view())
    assert screen.entries()[-1][1].startswith("smu2 not reachable")
    card = screen.instrument("smu2")
    assert card.property("statusText").startswith("Not reachable")
    assert "responding" not in card.property("statusText")


# --- C4: the refusal banner ----------------------------------------------------------------------------


def refuse_connect(screen: BenchScreen) -> None:
    screen.live.refuse["connect"] = Refused(Problem("not-found", {"name": "smu1"}))
    screen.bench.connectInstrument("smu1")
    until(lambda: banner(screen), what="the banner")
    screen.shown.settle()


def test_the_banner_has_a_close_button(bench_screen: Make) -> None:
    screen = ready(bench_screen)
    refuse_connect(screen)
    assert (
        screen.handle("banners.messageBanner").part("closeButton").property("label")
        == "Close"
    )
    screen.shown.click(screen.handle("banners.messageBanner").part("closeButton"))
    until(lambda: not banner(screen), what="the banner closed")


def test_the_banner_goes_when_the_same_action_later_works_and_the_focus_stays(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    screen.focus_on(screen.field(set_field(screen)))
    focus = screen.focus_id()
    assert focus is not None
    refuse_connect(screen)
    assert screen.focus_id() == focus
    del screen.live.refuse["connect"]
    screen.bench.connectInstrument("smu1")
    until(lambda: not banner(screen), what="the banner to go")
    assert screen.focus_id() == focus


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


def test_the_banner_goes_when_the_instrument_it_names_is_connected(
    bench_screen: Make,
) -> None:
    down = bench_fake.instrument(
        state="not reachable",
        reason=Problem("error", {"detail": "no answer"}),
        channels=(),
    )
    screen = ready(
        bench_screen, bench_fake.view(instruments=(down,), ready=False, next="connect")
    )
    screen.live.refuse["bind"] = Refused(
        Problem("not-connected", {"instrument": "smu1"})
    )
    screen.bench.bind("gate", "smu1:a")
    until(lambda: banner(screen), what="the banner")
    screen.show(bench_fake.view())
    until(lambda: not banner(screen), what="the banner to go")


def test_the_banner_goes_when_what_it_names_changes(bench_screen: Make) -> None:
    screen = ready(bench_screen)
    refuse_connect(screen)
    connecting = bench_fake.instrument(state="connecting", channels=())
    screen.show(bench_fake.view(instruments=(connecting,)))
    until(lambda: not banner(screen), what="the banner to go with the change")


# --- D1: "Set to" is empty once the channel is on its way ------------------------------------------------


def test_a_stray_enter_in_an_empty_set_field_does_nothing(bench_screen: Make) -> None:
    screen = ready(bench_screen)
    screen.focus_on(screen.field(set_field(screen)))
    screen.key(Qt.Key.Key_Return)
    screen.type_into(set_field(screen), "  ")
    screen.key(Qt.Key.Key_Return)
    screen.shown.settle()
    assert screen.live.called("set") == []
    assert not screen.handle("banners.messageBanner").shown()


def test_the_set_field_is_empty_after_a_walk_has_started(bench_screen: Make) -> None:
    screen = ready(bench_screen)
    screen.type_into(set_field(screen), "1")
    screen.key(Qt.Key.Key_Return)
    until(lambda: ("set", "gate", "1") in screen.live.calls, what="the set call")
    until(lambda: set_field(screen).property("text") == "", what="the field emptied")
    screen.key(Qt.Key.Key_Return)  # a stray Enter does not walk there again
    screen.shown.settle()
    assert len(screen.live.called("set")) == 1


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


def test_a_refused_set_keeps_its_text_with_the_reason(bench_screen: Make) -> None:
    screen = ready(bench_screen)
    screen.live.refuse["set"] = Refused(Problem("beyond-limit", {"value": 25.0}))
    screen.type_into(set_field(screen), "30")
    screen.key(Qt.Key.Key_Return)
    until(lambda: set_field(screen).property("errorText") != "", what="the refusal")
    assert set_field(screen).property("text") == "30"


# --- D2: Esc in a limit field with a refused edit --------------------------------------------------------


def test_esc_in_a_limit_field_with_a_refused_edit_restores_the_saved_value(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    screen.live.refuse["set_limit"] = Refused(
        Problem("invalid", {"reason": "negative"})
    )
    field = screen.limits("gate")[0]
    screen.type_into(field, "-1")
    screen.key(Qt.Key.Key_Return)
    until(lambda: field.property("errorText") != "", what="the refusal")
    assert field.property("text") == "-1"
    asked = len(screen.live.called("set_limit"))
    screen.key(Qt.Key.Key_Escape)
    until(lambda: field.property("errorText") == "", what="the error cleared")
    assert field.property("text") == "25"
    assert len(screen.live.called("set_limit")) == asked  # nothing more was sent
    assert screen.shown.bridges.shell.project != ""  # that Esc was the field's


TOO_LARGE = (
    LimitView("max_voltage", "V", 25.0),
    LimitView("max_step", "V", 0.5),
    LimitView("step_delay", "s", 90.0, "too-large"),
)


def too_large_view() -> Any:
    return bench_fake.view(
        roles=(
            bench_fake.role(
                "gate", "smu1:a", limits=TOO_LARGE, limits_state="incomplete",
                can_set=False, cannot_set_why="no-limits",
            ),
            bench_fake.role("drain", "smu1:b"),
        ),
        ready=False,
        waiting=(Problem("limits-incomplete", {"role": "gate"}),),
    )  # fmt: skip


def test_a_delay_over_the_bound_is_said_in_words_and_esc_shows_the_file_again(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, too_large_view())
    delay = screen.limits("gate")[2]
    assert delay.property("text") == "90"
    assert delay.property("errorText") == "At most 60 s."  # the file's value, refused
    screen.live.refuse["set_limit"] = Refused(
        Problem("invalid", {"reason": "too-large", "max": 60.0})
    )
    screen.type_into(delay, "120")
    screen.key(Qt.Key.Key_Return)
    until(
        lambda: ("set_limit", "gate", "step_delay", "120") in screen.live.calls,
        what="sent",
    )
    assert delay.property("text") == "120"
    assert delay.property("errorText") == "At most 60 s."
    asked = len(screen.live.called("set_limit"))
    screen.key(Qt.Key.Key_Escape)
    until(lambda: delay.property("text") == "90", what="the file's value back")
    assert (
        delay.property("errorText") == "At most 60 s."
    )  # still the file's, until corrected
    assert len(screen.live.called("set_limit")) == asked
    assert screen.shown.bridges.shell.project != ""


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


def readings_state(card: Handle) -> list[tuple[str, bool, bool]]:
    """Each visible text of the readings: (text, cut, fits); plain data."""
    return [
        (t.property("text"), t.property("truncated") is True, fits(t))
        for t in walk(card.part("readingsRow").item(), "the readings of a card")
        if t.isVisible()
        and isinstance(t.property("text"), str)
        and t.property("implicitWidth") is not None
    ]


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("language", ["en", "it"])
@pytest.mark.parametrize("width", [MIN_WIDTH, 1120, 1400])
def test_the_readings_never_elide_and_the_controls_wrap_under_them(
    bench_screen: Make, width: int, language: str, scheme: str
) -> None:
    screen = ready(bench_screen)
    screen.handle("shell.nav.schemeSwitch").activated.emit(scheme)
    switch(screen, language)
    window = screen.shown.window
    window.resize(width, 700)
    screen.shown.wait_until(lambda: window.width() == width, "the width")
    screen.shown.settle()
    window.grabWindow()  # lays out what is waiting
    heights = []
    for role in ("gate", "drain"):
        card = screen.card(role)
        shown = readings_state(card)
        assert shown, role
        for text, cut, whole in shown:
            assert not cut and whole, (role, text, width)
        readings = card.part("readingsRow").rect_in(card)
        controls = card.part("setField").rect_in(card)
        button = card.part("setButton").rect_in(card)
        beside = controls.left() >= readings.right() - 1
        under = controls.top() >= readings.bottom() - 1
        assert beside or under, (role, width, "the controls cover the readings")
        assert button.right() <= card.width() + 1, (role, width)
        heights.append(card.height())
    assert heights[0] == heights[1], (width, language, "the cards differ in height")
    assert screen.shown.warnings == []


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
    act(screen.shown.bridges.settings, "setShowSimulated", value=False)
    until(
        lambda: not screen.handle("popups.addSheet").property("visible"),
        what="the sheet closed",
    )
    screen.wait(lambda: in_the_bench(screen), "the focus on the bench")
    assert screen.shown.warnings == []


def test_turning_simulated_instruments_off_closes_an_instrument_dialog_first(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    open_menu(screen, "smu1")
    pick(screen, 1)  # Rename
    dialog = screen.open_at("popups.dialogs.rename")
    act(screen.shown.bridges.settings, "setShowSimulated", value=False)
    until(lambda: not dialog.property("visible"), what="the dialog closed")
    screen.wait(lambda: in_the_bench(screen), "the focus on the bench")
    assert screen.shown.warnings == []


# --- the words of the two reasons a close can fail ------------------------------------------------------


@pytest.mark.parametrize(
    ("reason", "words"),
    [
        ("close-still-running", "The bench was still closing. Check the instruments."),
        ("close-failed", "The bench did not close cleanly: check the instruments."),
    ],
)
def test_a_zero_that_could_not_end_says_which_close_reason_in_words(
    bench_screen: Make, reason: str, words: str
) -> None:
    screen, gate = gated(bench_screen, stuck=True)
    screen.live.zero_not_safe = (NotSafe("", "", Problem(reason)),)
    stuck(screen, gate)
    assert rows(screen) == [words]
    assert screen.shown.warnings == []


@pytest.mark.parametrize(
    ("reason", "words"),
    [
        ("close-still-running", "The bench was still closing. Check the instruments."),
        ("close-failed", "The bench did not close cleanly: check the instruments."),
    ],
)
def test_a_close_that_failed_says_which_reason_in_words_on_the_next_screen(
    bench_screen: Make, reason: str, words: str
) -> None:
    screen, gate = gated(bench_screen)
    screen.live.not_safe = (NotSafe("", "", Problem(reason)),)
    gate.set()
    screen.to_overview()
    screen.key(Qt.Key.Key_Escape)
    until(lambda: at_the_projects(screen), what="the projects")
    until(screen.handle("shell.start.startMessage").shown, what="the message")
    assert screen.handle("shell.start.startMessage").property("text") == words
    assert screen.shown.warnings == []
