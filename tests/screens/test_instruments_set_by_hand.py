"""A channel set by hand on the Instruments page: "Set to [value] Set" on every output channel's
row, the walk shown ("going to 1 V") with Stop, a refusal said under the field, Esc, and off
during a run and while the instrument is not connected, with the reason. Meters have none."""

from __future__ import annotations

import time

from dataclasses import replace
from typing import Any

from nanoapp_core.errors import Refused
from nanoapp_core.live.views import ReadingView, WalkView
from nanoapp_sdk.problem import Problem
from PySide6.QtCore import Qt

from tests.bridges_support import until
from tests.harness.instruments import InstrumentsScreen, Make, ready
from tests.harness.screen import accessible
from tools.fakes import instruments as instruments_fake

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")


def parts(screen: InstrumentsScreen, key: str = "smu1:a") -> tuple[Any, Any, Any]:
    row = screen.row(key)
    return (
        row.part("setRow.setField"),
        row.part("setRow.setButton"),
        row.part("setRow.setNote"),
    )


def at(output: float | None, walk: WalkView | None = None) -> Any:
    """The view with the gate channel at `output` (reading it), walking to `walk`."""
    reading = ReadingView("voltage", "V", output or 0.0, instruments_fake.READ_AT)
    gate = instruments_fake.role(
        "gate", "smu1:a", output=output, walk=walk, readings=(reading,)
    )
    return replace(
        instruments_fake.view(), roles=(gate, instruments_fake.role("drain", "smu1:b"))
    )


def test_an_output_channel_goes_to_the_value_typed_and_shows_it_on_its_way(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    field, button, note = parts(screen)
    assert field.shown() and button.shown() and not note.shown()
    assert (field.property("unit"), button.property("text")) == ("V", "Set")
    assert parts(screen, "smu1:b")[0].shown()  # every output channel has its own
    screen.type_into(field, "1")
    pressed = time.monotonic()
    screen.shown.click(button)
    until(lambda: ("smu1:a", "1") in screen.live.called("set"), what="the set call")
    assert field.property("text") == ""
    screen.show(
        at(0.4, WalkView(1.0, "walking", 3.0)),
        lambda: note.shown() and button.property("text") == "Stop",
    )
    assert note.property("text") == "going to 1 V · about 3 s"
    screen.shown.click(button)
    if time.monotonic() - pressed < 0.3:  # the second press of a double click
        assert screen.live.called("stop") == []

    def stopped() -> bool:
        screen.shown.click(button)
        return ("smu1:a",) in screen.live.called("stop")

    until(stopped, what="the stop call")
    screen.show(at(1.0), lambda: button.property("text") == "Set")
    assert note.property("text") == "set to 1.000 V"
    assert screen.row("smu1:a").part("nowLabel").property("text") == "now 1.000 V"


def test_a_value_beyond_the_maximum_is_said_under_the_field_and_esc_clears_it(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    field, button, note = parts(screen)
    screen.live.refuse["set"] = Refused(Problem("beyond-limit", {"value": 25.0}))
    screen.type_into(field, "30")
    screen.key(Qt.Key.Key_Return)
    until(
        lambda: field.property("errorText") == "Beyond the safety limit (25).",
        what="the words",
    )
    assert field.property("text") == "30" and not note.shown()
    assert button.property("text") == "Set"  # nothing moves
    assert parts(screen, "smu1:b")[0].property("errorText") == ""
    screen.key(Qt.Key.Key_Escape)
    until(lambda: field.property("errorText") == "", what="the refusal gone")
    assert field.property("text") == ""


def test_the_controls_are_off_in_a_run_with_the_reason(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    running = replace(
        instruments_fake.view(), lent=True, ready=False, waiting=(Problem("in-run"),)
    )
    screen.show(running, lambda: not parts(screen)[0].property("enabled"))
    for field, button, _ in (parts(screen), parts(screen, "smu1:b")):
        assert (
            field.property("enabled") is False and button.property("enabled") is False
        )
        assert "A run is going" in accessible(field, "Description")
        assert "A run is going" in accessible(button, "Description")


def test_the_controls_are_off_while_the_instrument_is_not_connected_with_the_reason(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen)
    lost = replace(
        instruments_fake.view(),
        instruments=(instruments_fake.instrument(state="not reachable"),),
    )
    screen.show(lost, lambda: not parts(screen)[0].property("enabled"))
    field, button, _ = parts(screen)
    assert button.property("enabled") is False
    assert "smu1 is not connected" in accessible(field, "Description")
    assert "smu1 is not connected" in accessible(button, "Description")


def test_a_meter_channel_has_no_set_controls(instruments_screen: Make) -> None:
    screen = ready(instruments_screen)
    meter = instruments_fake.instrument(channel_settings=(("a", "V"),))
    screen.show(
        replace(instruments_fake.view(), instruments=(meter,)),
        lambda: not parts(screen, "smu1:b")[0].shown(),
    )
    assert parts(screen, "smu1:a")[0].shown()
