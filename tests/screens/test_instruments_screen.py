"""The instruments screen on a fake live instruments: what each state shows (M5 step 7, tests 1 and 2)."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import replace
from typing import Any, NamedTuple

import pytest
from nanoapp_core.errors import Refused
from nanoapp_core.live.views import NotSafe, ZeroView
from PySide6.QtCore import Qt

from tests.harness.instruments import InstrumentsScreen, Make, ready, searches
from tests.bridges_support import until
from tests.harness.items import checked, walk
from tests.screens.test_screens import box
from tools.fakes import instruments as instruments_fake
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")

READY = "Ready"
SMU1 = ("ok", "smu1 connected · Simulated")


def two_lost() -> object:
    base = instruments_fake.attention_view()
    third = replace(base.instruments[1], name="smu3", address="SIM::8")
    return replace(
        base,
        instruments=base.instruments + (third,),
        waiting=(
            Problem("not-connected", {"instrument": "smu2"}),
            Problem("not-connected", {"instrument": "smu3"}),
        ),
    )


# name, view, status text, main action (a ready instruments points on to the experiments), zero button enabled, status line entries
STATES = [
    ("ready", instruments_fake.view, READY, True, [SMU1]),
    (
        "attention",
        instruments_fake.attention_view,
        "Not ready · 1 instrument not reachable",
        True,
        [SMU1, ("bad", "smu2 not reachable · Simulated")],
    ),
    (
        "two lost",
        two_lost,
        "Not ready · 2 instruments not reachable",
        True,
        [
            SMU1,
            ("bad", "smu2 not reachable · Simulated"),
            ("bad", "smu3 not reachable · Simulated"),
        ],
    ),
    (
        "empty",
        instruments_fake.empty_view,
        "Not ready · no instrument",
        False,
        [],
    ),
    (
        "missing",
        instruments_fake.missing_view,
        "Not ready · no instrument",
        False,
        [],
    ),
    (
        "accepted",
        instruments_fake.accepted_view,
        "Ready",
        True,
        [SMU1, ("warn", "back gate: no limits, accepted")],
    ),
    (
        "walking",
        instruments_fake.walking_view,
        "Ready · back gate at 0.800 V",
        True,
        [SMU1, ("warn", "back gate at 0.800 V")],
    ),
]


@pytest.mark.parametrize(
    ("view", "status", "zero", "entries"),
    [s[1:] for s in STATES],
    ids=[s[0] for s in STATES],
)
def test_each_state_shows_its_header_main_action_and_status_line(
    instruments_screen: Make,
    view: Callable[[], object],
    status: str,
    zero: bool,
    entries: list[tuple[str, str]],
) -> None:
    screen = ready(instruments_screen, view())
    assert screen.handle("header.status").property("text") == status
    # the title line holds the same buttons whatever the instruments say
    assert (
        screen.handle("header.experimentsButton").property("text")
        == "Go to experiments"
    )
    assert screen.handle("header.addButton").property("text") == "Add instrument"
    assert screen.handle("header.zeroButton").property("text") == "All outputs to 0 V"
    assert screen.handle("header.zeroButton").property("enabled") is zero
    assert screen.entries() == entries
    if not entries:
        assert (
            screen.handle("shell.statusLine").property("stateText")
            == "No instruments in use"
        )
    assert screen.shown.warnings == []


def test_the_ready_instruments_show_its_instruments_channels_and_limits(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_fake.view())
    card = screen.instrument("smu1")
    assert card.property("tag") == "Simulated"
    assert card.property("statusText") == "Connected"
    assert card.property("description") == "Simulated source meter"
    assert [r.property("value") for r in screen.rows()] == ["smu1:a", "smu1:b"]
    assert [f.property("text") for f in screen.limits("smu1:a")] == [
        "25",
        "1",  # µA
        "1",
        "0.3",
    ]
    assert [f.property("text") for f in screen.limits("smu1:b")] == [
        "1",
        "100",  # µA
        "0.1",
        "0.3",
    ]
    assert [f.property("unit") for f in screen.limits("smu1:a")] == [
        "V",
        "µA",
        "V",
        "s",
    ]


def test_with_no_driver_the_body_explains_and_offers_the_simulated_ones(
    instruments_screen: Make,
) -> None:
    screen = ready(
        instruments_screen, instruments_fake.nodriver_view(), simulated=False
    )
    assert screen.handle("banners.noDriverState").shown()
    button = screen.handle("banners.showSimulated")
    assert button.property("text") == "Show simulated instruments"
    assert screen.shown.bridges.settings.showSimulated is False
    screen.shown.click(button)
    until(lambda: screen.shown.bridges.settings.showSimulated)


def test_a_damaged_file_is_shown_first_with_where_its_copy_is(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_fake.problem_view())
    text = screen.shown_in("banners.problems")[0].property("text")
    assert "instruments.toml.damaged" in text and "could not be read" in text


def test_the_instruments_that_is_opening_shows_a_quiet_line_and_no_cards(
    instruments_screen: Make,
) -> None:
    gate = threading.Event()

    def hold(live) -> None:
        live.open_gate = gate

    screen = instruments_screen(instruments_fake.view(), setup=hold)
    try:
        until(lambda: screen.instruments.opening, what="opening")
        screen.shown.settle()
        assert (
            screen.handle("header.status").property("text")
            == "Opening the instruments…"
        )
        assert screen.handle("header.status").property("status") == "busy"
        assert screen.handle("banners.openingLine").shown()
        assert screen.instrument_cards() == [] and screen.rows() == []
        assert not screen.handle("instruments.emptyCard").shown()
        assert screen.shown.warnings == []
    finally:
        gate.set()
    until(lambda: screen.instruments.active, what="the instruments")
    assert not screen.handle("banners.openingLine").shown()


def test_outputs_to_zero_shows_busy_and_is_disabled_while_it_runs(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_fake.view())
    button = screen.handle("header.zeroButton")
    assert button.property("enabled") is True and button.property("busy") is False
    screen.shown.click(button)
    until(lambda: ("zero",) in screen.live.calls, what="the zero call")
    screen.show(instruments_fake.view(zero=ZeroView("running")))
    assert screen.handle("header.zeroButton").property("busy") is True
    assert screen.handle("header.zeroButton").property("enabled") is False
    screen.show(instruments_fake.view(zero=ZeroView("idle")))
    assert screen.handle("header.zeroButton").property("busy") is False


def test_a_zero_that_failed_lists_the_channels_with_try_again(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_fake.view())
    failed = instruments_fake.view(
        zero=ZeroView("failed", instruments_fake.stuck_notes())
    )
    screen.show(failed)
    message = screen.handle("banners.notSafeMessage").property("text")
    # the gate was lost and its instrument answers again (C2): the banner says so and offers the zero
    assert "drain" in message and "smu1 is back." in message
    assert (
        screen.handle("banners.notSafeMessage.actionButton").property("text")
        == "All outputs to 0 V"
    )
    # nothing lost, only a zero that failed: the plain "Try again"
    both = (
        NotSafe("gate", "smu1:a", Problem("driver-said", {"detail": "failed"})),
        NotSafe("drain", "smu1:b", Problem("driver-said", {"detail": "failed"})),
    )
    screen.show(instruments_fake.view(zero=ZeroView("failed", both)))
    message = screen.handle("banners.notSafeMessage").property("text")
    assert "gate" in message and "drain" in message and "is back" not in message
    assert (
        screen.handle("banners.notSafeMessage.actionButton").property("text")
        == "Try again"
    )


# --- F1: the frame never moves ---------------------------------------------------------------------


def frame(screen: InstrumentsScreen) -> tuple:
    return (
        box(screen.handle("shell.nav")),
        box(screen.handle("header")),
        box(screen.handle("shell.statusLine")),
    )


def test_the_frame_is_the_same_with_every_overlay_open(
    instruments_screen: Make,
) -> None:
    from PySide6.QtCore import Qt

    screen = ready(instruments_screen, instruments_fake.attention_view())
    reference = frame(screen)
    app = screen.shown

    def check(label: str) -> None:
        app.settle()
        assert frame(screen) == reference, label

    for sheet, opener in (
        ("popups.addSheet", lambda: screen.ctrl(Qt.Key.Key_I)),
        ("shell.settings", lambda: screen.ctrl(Qt.Key.Key_Comma)),
        ("shell.finder", lambda: screen.ctrl(Qt.Key.Key_F)),
    ):
        opener()
        screen.open_at(sheet)
        check(sheet)
        screen.key(Qt.Key.Key_Escape)
        app.wait_until(
            lambda sheet=sheet: not screen.handle(sheet).property("opened"), sheet
        )
    screen.focus_on(screen.handle("grid"))
    screen.key(Qt.Key.Key_Menu)
    screen.open_at("popups.dialogs.menu")
    check("instrumentMenu")
    screen.key(Qt.Key.Key_Escape)
    assert app.warnings == []


def status(screen: InstrumentsScreen) -> tuple[str, str]:
    item = screen.handle("header.status")
    return item.property("status"), item.property("text")


# --- MUST 2: a refusal in the add sheet is shown only there ---------------------------------------------


def test_a_refusal_in_the_add_sheet_shows_nowhere_else_and_nothing_stays_after_the_fix(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_fake.add_view())
    screen.ctrl(Qt.Key.Key_I)
    screen.open_at("popups.addSheet")
    screen.live.refuse["add_instrument"] = Refused(Problem("exists", {"name": "smu1"}))
    screen.type_into(screen.visible("popups.addSheet.instrumentName"), "smu1")
    screen.key(Qt.Key.Key_Return)
    until(
        lambda: (
            screen.handle("popups.addSheet.instrumentName").property("errorText") != ""
        ),
        what="the refusal in the sheet",
    )
    screen.shown.settle()
    assert not screen.handle(
        "banners.messageBanner"
    ).shown()  # no banner behind the sheet
    assert screen.handle("body").property("visible")
    # The name is corrected and the add works: the sheet closes, nothing stale is left.
    del screen.live.refuse["add_instrument"]
    screen.type_into(screen.visible("popups.addSheet.instrumentName"), "smu7")
    screen.key(Qt.Key.Key_Return)
    until(
        lambda: not screen.handle("popups.addSheet").property("opened"),
        what="the sheet closing",
    )
    screen.shown.settle()
    assert not screen.handle("banners.messageBanner").shown()
    assert screen.shown.warnings == []


# --- MUST 3: the header never says "limits set" unless every bound role has them -----------------------------


# --- MUST 4: a missing instrument says why, in the header too --------------------------------------------------


# --- the warning opens only when the core accepted it ----------------------------------------------------------


# --- a closed channel box never binds on an arrow key ----------------------------------------------------------


MIN_WIDTH = 960  # Theme.windowMinWidth


def language(screen: InstrumentsScreen, code: str) -> None:
    screen.handle("shell.nav.languageSwitch").activated.emit(code)
    until(lambda: screen.shown.bridges.language.language == code, what=code)
    screen.shown.settle()


# --- "Search for instruments" is not "Add instrument" ---------------------------------------


def test_search_for_instruments_searches_even_when_the_sheet_is_already_open(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    screen.ctrl(Qt.Key.Key_I)
    screen.open_at("popups.addSheet")
    until(lambda: searches(screen) == 1, what="the search of the opening")
    screen.handle("").invoke("searchInstruments")
    until(lambda: searches(screen) == 2, what="a fresh search")
    assert screen.handle("popups.addSheet").property("opened")
    assert screen.shown.warnings == []


# --- the right side of the status line elides from its left ---------------------------------


def long_status_view() -> Any:
    """Two instruments with long names and a gate that works without limits: the longest right side."""
    base = instruments_fake.accepted_view()
    first = replace(base.instruments[0], name="source-meter-one")
    second = replace(first, name="source-meter-two", channels=("two:a", "two:b"))
    return replace(base, instruments=(first, second))


class Label(NamedTuple):
    truncated: bool
    content: float
    width: float


class Entry(NamedTuple):
    """One entry of the status line, measured at one instant: plain data, no item."""

    left: float
    right: float
    width: float
    elide: Any
    natural: Any
    labels: list[Label]


class Strip(NamedTuple):
    width: float
    left: float  # on the scene
    right: float
    entries: list[Entry]


def entry_boxes(screen: InstrumentsScreen) -> Strip:
    """The container of the entries and the entries shown in it, left to right."""
    box = screen.visible("shell.statusLine.entryBox").item()
    shown = []
    for child in box.childItems():
        child = checked(child, "an entry of the status line")
        if not (child.isVisible() and child.width() > 0):
            continue
        # the entry itself comes first in the walk: its labels are what is below it
        below = list(walk(child, "an entry of the status line"))[1:]
        labels = [
            Label(
                i.property("truncated") is True,
                i.property("contentWidth") or 0,
                i.width(),
            )
            for i in below
            if i.property("truncated") is not None
        ]
        shown.append(
            Entry(
                child.x(),
                child.x() + child.width(),
                child.width(),
                child.property("elide"),
                child.property("naturalWidth"),
                labels,
            )
        )
    return Strip(
        box.width(),
        box.mapToScene(box.boundingRect().topLeft()).x(),
        box.mapToScene(box.boundingRect().topRight()).x(),
        sorted(shown, key=lambda found: found.left),
    )


def test_at_the_narrowest_window_the_longest_right_side_is_cut_not_dropped(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, long_status_view())
    window = screen.shown.window
    window.resize(MIN_WIDTH, 700)
    screen.shown.wait_until(lambda: window.width() == MIN_WIDTH, "the width")
    screen.shown.settle()
    window.grabWindow()
    strip = entry_boxes(screen)
    last = strip.entries[
        -1
    ]  # the rightmost entry shows whole: its text is the gate's or an instrument's
    assert abs(last.right - strip.width) <= 1
    assert last.labels and not any(label.truncated for label in last.labels)
    wide = window.width() * 2
    window.resize(wide, 700)
    screen.shown.wait_until(lambda: window.width() == wide, "the width")
    screen.shown.settle()
    window.grabWindow()
    assert len(entry_boxes(screen).entries) == 3  # there is room, all show


# --- the elapsed-time timer ---------------------------------------------------------------------


def test_the_preparing_timer_runs_only_while_preparing_and_the_screen_is_shown(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_fake.preparing_view())
    timer = screen.handle("preparingTimer")
    instruments = screen.handle("")
    assert timer.property("running") is True
    instruments.setProperty("visible", False)  # the user is somewhere else
    screen.shown.settle()
    assert timer.property("running") is False
    instruments.setProperty("visible", True)
    screen.shown.settle()
    assert timer.property("running") is True
    screen.show(instruments_fake.view())  # nothing is preparing
    assert timer.property("running") is False
    assert screen.shown.warnings == []


@pytest.mark.parametrize(
    ("code", "action"), [("runs-waiting", "Open the queue"), ("in-run", "")]
)
def test_a_refused_show_simulated_button_says_why_on_the_page(
    instruments_screen: Make, code: str, action: str
) -> None:
    screen = ready(
        instruments_screen, instruments_fake.nodriver_view(), simulated=False
    )
    screen.shown.bridges.settings.reopen_refusal = lambda: code
    screen.shown.click(screen.handle("banners.showSimulated"))
    screen.shown.settle()
    banner = screen.handle("banners.messageBanner")
    assert banner.shown() and banner.property("actionLabel") == action
    assert screen.shown.window.property("message") == ""


def test_a_channel_a_run_holds_is_named_by_its_role_there(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_fake.walking_view())
    run = screen.shown.bridges.run

    def holds(channels: dict[str, Any]) -> None:
        run._set(runForm={**run.runForm, "holds": channels})
        screen.shown.settle()

    holds({"smu1:a": {"label": "Drain", "index": -1}})
    assert screen.handle("header.status").property("text") == (
        "Ready · Drain at 0.800 V"
    )
    assert screen.entries() == [SMU1, ("warn", "Drain at 0.800 V")]
    holds({"smu1:a": {"label": "Sources", "index": 1}})
    assert screen.entries() == [SMU1, ("warn", "Sources 2 at 0.800 V")]
    holds({"smu1:b": {"label": "Drain", "index": -1}})  # not this channel
    assert screen.entries() == [SMU1, ("warn", "back gate at 0.800 V")]
