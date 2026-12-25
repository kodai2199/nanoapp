"""The Confirm limits button: shown while a typed limit is not yet handed to the instruments, on the channel's row;
a click sends the typed limits, once. Leaving the field still confirms it."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt

from tests.bridges_support import until
from tests.harness.instruments import Make, ready
from tests.harness.items import Handle, walk

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")


def _instruments_takes(screen, channel: str, limit: str, value: float) -> None:
    """The core took the limit: the next view holds the value (the fake core does not do it by itself)."""
    view = screen.live.current
    (item,) = view.instruments
    shown = tuple(
        (name, tuple(replace(f, value=value) if f.name == limit else f for f in fields))
        if name == channel
        else (name, fields)
        for name, fields in item.channel_limits
    )
    screen.show(replace(view, instruments=(replace(item, channel_limits=shown),)))


def _shown(inside: Handle) -> int:
    """How many Confirm limits buttons inside `inside`."""
    return sum(
        1
        for item in walk(inside.item(), "Confirm limits")
        if item.objectName() == "confirmLimits" and item.isVisible()
    )


def test_a_typed_limit_shows_the_button_and_a_click_sends_it_once(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    row = screen.row("smu1:a")
    assert _shown(row) == 0
    screen.type_into(screen.limits("smu1:a")[0], "30")
    assert _shown(row) == 1
    button = row.part("confirm")
    assert button.property("text") == "Confirm limits"
    assert _shown(screen.row("smu1:b")) == 0
    sent = len(screen.live.called("set_channel_limit"))
    screen.shown.click(button)
    until(
        lambda: len(screen.live.called("set_channel_limit")) > sent,
        what="the limit sent",
    )
    assert screen.live.called("set_channel_limit")[sent:] == [
        ("smu1", "a", "max_voltage", "30")
    ]
    _instruments_takes(screen, "a", "max_voltage", 30.0)
    until(lambda: _shown(row) == 0, what="the button gone")
    # the field kept the focus; leaving it now sends nothing more
    screen.focus_on(screen.handle("instruments.grid").item())
    assert len(screen.live.called("set_channel_limit")) == sent + 1


def test_leaving_the_field_still_confirms_it(instruments_screen: Make) -> None:
    screen = ready(instruments_screen)
    row = screen.row("smu1:a")
    screen.type_into(screen.limits("smu1:a")[2], "2")
    assert _shown(row) == 1
    screen.key(Qt.Key.Key_Tab)
    until(
        lambda: (
            screen.live.called("set_channel_limit")[-1:]
            == [("smu1", "a", "max_step", "2")]
        ),
        what="the limit sent",
    )


def test_the_same_limit_typed_another_way_reads_as_it_was_and_the_button_goes(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    row, field = screen.row("smu1:a"), screen.limits("smu1:a")[0]
    _instruments_takes(screen, "a", "max_voltage", 30.5)
    for typed in ("30,50", "30,50", "30500 mV"):
        screen.type_into(field, typed)
        assert _shown(row) == 1
        screen.key(Qt.Key.Key_Return)
        until(lambda: _shown(row) == 0, what="the button gone")
        assert screen.limits("smu1:a")[0].property("text") == "30.5"


def test_a_space_in_an_empty_limit_is_no_change(instruments_screen: Make) -> None:
    screen = ready(instruments_screen)
    row, field = screen.row("smu1:a"), screen.limits("smu1:a")[0]
    _instruments_takes(screen, "a", "max_voltage", None)
    until(lambda: field.property("text") == "", what="no limit")
    screen.type_into(field, " ")
    screen.key(Qt.Key.Key_Return)
    until(lambda: _shown(row) == 0, what="the button gone")
    assert screen.limits("smu1:a")[0].property("text") == ""
