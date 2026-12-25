"""The instruments, state by state: every instrument's card shows all its channels, editable, whether it is
connected or not, and says what to do next: Cancel while connecting, Connect again after a failure,
Connect once disconnected; the title line holds the three buttons; limits read with SI prefixes."""

from __future__ import annotations

import time

import pytest
from PySide6.QtCore import Qt
from tools.fakes import instruments as instruments_fake

from tests.bridges_support import until
from tests.harness.instruments import Make, ready, searches
from tests.harness.items import position

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")

# what each state of the card says, the button it offers and the core's call that button makes
STATES = {
    "connecting": ("Connecting…", "Cancel", "disconnect"),
    "failed": ("Not reachable", "Connect again", "connect"),
    "disconnected": ("Not connected", "Connect", "connect"),
}


def lost(state: str):
    return instruments_fake.STATES[state]()


def test_the_title_line_has_experiments_in_white_and_add_instrument_beside_it(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    zero, go, add = (
        screen.handle(f"header.{name}")
        for name in ("zeroButton", "experimentsButton", "addButton")
    )
    assert [b.property("text") for b in (zero, go, add)] == [
        "All outputs to 0 V",
        "Go to experiments",
        "Add instrument",
    ]
    assert [b.property("variant") for b in (zero, go, add)] == [
        "plain",
        "plain",
        "accent",
    ]  # only Add instrument is blue
    assert position(zero.item())[1] < position(go.item())[1] < position(add.item())[1]
    screen.shown.click(add)
    sheet = screen.open_at("popups.addSheet")
    screen.key(Qt.Key.Key_Escape)
    until(lambda: not sheet.property("visible"), what="closing")
    screen.shown.click(go)
    until(
        lambda: screen.shown.bridges.shell.section == "experiments",
        what="the experiments",
    )


def test_the_title_line_buttons_stay_whatever_the_instruments_say(
    instruments_screen: Make,
) -> None:
    for state in ("attention", "connecting", "empty"):
        screen = ready(instruments_screen, instruments_fake.STATES[state]())
        assert screen.handle("header.experimentsButton").property("visible")
        assert screen.handle("header.addButton").property("visible"), state


def test_the_title_counts_what_is_connected_and_its_channels(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    window = screen.shown.window
    window.resize(1400, 900)
    screen.shown.wait_until(lambda: window.width() == 1400, "the width")
    screen.shown.settle()
    counts = screen.handle("header.countsLabel")
    assert counts.property("text") == "1 connected · 2 channels"
    assert counts.property("visible")
    screen.show(instruments_fake.connecting_view())
    assert counts.property("text") == "0 of 1 connected · 2 channels"
    assert screen.items("instrumentsTitle") == [], (
        "no second heading under the page title"
    )


def test_the_count_gives_way_when_the_buttons_leave_no_room(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    window = screen.shown.window
    window.resize(1024, 768)
    screen.shown.wait_until(lambda: window.width() == 1024, "the width")
    screen.shown.bridges.queue.assign(waiting=3)  # its chip takes the room first
    screen.shown.settle()
    assert not screen.handle("header.countsLabel").property("visible")


def test_each_channel_reads_its_value_at_the_end_of_its_row(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    assert [h.property("text") for h in screen.row_parts("nowLabel")] == [
        "now 0.000 V",
        "now 0.100 V",
    ]
    screen.show(instruments_fake.connecting_view())
    assert (
        screen.row_parts("nowLabel") == []
    )  # nothing is read while it is not connected


def test_the_current_limit_reads_one_micro_ampere_not_a_decimal_of_amps(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    gate, drain = screen.limits("smu1:a"), screen.limits("smu1:b")
    assert [(f.property("text"), f.property("unit")) for f in (gate[1], drain[1])] == [
        ("1", "µA"),
        ("100", "µA"),
    ]
    assert gate[0].property("unit") == "V" and gate[0].property("text") == "25"


@pytest.mark.parametrize(
    ("typed", "sent"),
    [("5", "5"), ("5 mA", "5 mA"), ("2u", "2u"), ("1e-6", "1e-6")],
)
def test_a_current_limit_typed_in_the_field_goes_to_the_bridge_as_typed(
    instruments_screen: Make, typed: str, sent: str
) -> None:
    screen = ready(instruments_screen)
    field = screen.limits("smu1:a")[1]
    screen.type_into(field, typed)
    screen.key(Qt.Key.Key_Return)
    until(
        lambda: (
            ("smu1", "a", "current_limit", sent)
            in screen.live.called("set_channel_limit")
            or ("smu1", "a", "current_limit", sent + "µ")
            in screen.live.called("set_channel_limit")
        ),
        what="the limit sent",
    )


@pytest.mark.parametrize("state", STATES)
def test_the_channels_show_and_save_while_the_instrument_is_not_connected(
    instruments_screen: Make, state: str
) -> None:
    screen = ready(instruments_screen, lost(state))
    assert [r.property("value") for r in screen.rows()] == ["smu1:a", "smu1:b"]
    assert [screen.wired(k).property("text") for k in ("smu1:a", "smu1:b")] == [
        "back gate",
        "drain",
    ]
    fields = screen.limits("smu1:a")
    assert [f.property("label") for f in fields][:2] == [
        "Maximum voltage",
        "Current limit (compliance)",
    ]
    assert all(f.property("enabled") for f in fields) and screen.wired(
        "smu1:a"
    ).property("enabled")
    screen.type_into(fields[0], "20")
    screen.key(Qt.Key.Key_Return)
    until(
        lambda: (
            ("smu1", "a", "max_voltage", "20")
            in screen.live.called("set_channel_limit")
        ),
        what="the limit saved",
    )
    screen.type_into(screen.wired("smu1:b"), "source")
    screen.key(Qt.Key.Key_Tab)
    until(
        lambda: ("smu1", "b", "source") in screen.live.called("set_wired_to"),
        what="the label saved",
    )


@pytest.mark.parametrize("state", STATES)
def test_every_state_says_what_it_is_and_has_its_next_action(
    instruments_screen: Make, state: str
) -> None:
    status, button, call = STATES[state]
    screen = ready(instruments_screen, lost(state))
    card = screen.instrument("smu1")
    assert card.property("statusText") == status
    action = card.part("actionButton")
    assert (
        action.property("text") == button
        and action.shown()
        and action.property("enabled")
    )
    screen.shown.click(action)
    until(
        lambda: screen.live.called(call) == [("smu1",)],
        what=f"the core asked to {call}",
    )


def test_the_second_press_of_a_double_click_on_connect_is_not_a_cancel(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, lost("disconnected"))
    pressed = time.monotonic()
    screen.shown.click(screen.instrument("smu1").part("actionButton"))
    until(lambda: screen.live.called("connect") == [("smu1",)], what="connect")
    screen.show(lost("connecting"))
    cancel = screen.instrument("smu1").part("actionButton")
    assert cancel.property("text") == "Cancel"
    screen.shown.click(cancel)
    if time.monotonic() - pressed < 0.3:  # else the double click was over
        assert screen.live.called("disconnect") == []

    def cancelled() -> bool:  # a later press is one
        screen.shown.click(cancel)
        return screen.live.called("disconnect") != []

    until(cancelled, what="the instrument cancelled")


def test_a_failure_gives_its_reason_in_words(instruments_screen: Make) -> None:
    screen = ready(instruments_screen, instruments_fake.failed_view())
    card = screen.instrument("smu1")
    reason = card.named_below("instrumentReason")
    assert (
        reason.property("visible")
        and reason.property("text") == "No answer at GPIB0::24"
    )
    assert card.property("statusText") == "Not reachable"
    screen.show(instruments_fake.disconnected_view())
    assert (
        not screen.instrument("smu1")
        .named_below("instrumentReason", visible=False)
        .property("visible")
    )


def test_a_connected_instrument_has_no_button_and_shows_model_and_address(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    card = screen.instrument("smu1")
    assert not card.part("actionButton").shown()
    assert (
        card.named_below("instrumentDescription").property("text")
        == "Simulated source meter · SIM::1"
    )
    assert card.property("statusText") == "Connected"


def test_the_connecting_card_shows_the_logo_busy_sign(instruments_screen: Make) -> None:
    screen = ready(instruments_screen, instruments_fake.connecting_view())
    card = screen.instrument("smu1")
    spinner = card.named_below("spinner")
    assert spinner.shown() and spinner.property("running")
    assert spinner.property("size") >= 20


def test_a_set_of_instruments_with_no_instrument_has_an_empty_card_with_both_ways_in(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_fake.empty_view())
    assert screen.handle("instruments.emptyCard").shown()
    assert not screen.handle("instruments.grid").shown()
    add, find = (
        screen.handle("instruments.emptyAdd"),
        screen.handle("instruments.emptyFind"),
    )
    assert (add.property("text"), find.property("text")) == (
        "Add instrument",
        "Find instruments",
    )
    before = searches(screen)
    screen.shown.click(find)
    sheet = screen.open_at("popups.addSheet")
    until(lambda: searches(screen) > before, what="the search")
    screen.key(Qt.Key.Key_Escape)
    until(lambda: not sheet.property("visible"), what="closing")
    screen.shown.click(add)
    screen.open_at("popups.addSheet")


def test_the_empty_card_goes_when_an_instrument_comes(instruments_screen: Make) -> None:
    screen = ready(instruments_screen, instruments_fake.empty_view())
    screen.show(instruments_fake.view())
    assert not screen.handle("instruments.emptyCard").shown()
    assert screen.instrument("smu1").shown()
