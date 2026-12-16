"""The Instruments page on the simulated SR830 and 34401A (spec R11): the channels with their
limits and live readings in words, and what "All outputs to 0 V" does with the SINE OUT."""

from __future__ import annotations

from PySide6.QtCore import QPoint
from PySide6.QtTest import QTest

from tests.harness.instruments import InstrumentsScreen, Make, ready, texts
from tests.screens.test_instruments_screen_explore import switch
from tools.fakes import instruments as instruments_fake

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")

CHANNELS = [
    "ref",
    "sine",
    "aux1",
    "aux2",
    "aux3",
    "aux4",
    "in1",
    "in2",
    "in3",
    "in4",
    "in",
]


def _fields(screen: InstrumentsScreen, channel: str) -> list[tuple[str, str, str, str]]:
    """(label, unit, text, placeholder) of each limit field of `lockin1:<channel>`."""
    return [
        (
            f.property("label"),
            f.property("unit"),
            f.property("text"),
            f.property("placeholderText"),
        )
        for f in screen.limits(f"lockin1:{channel}")
    ]


def test_every_channel_of_the_sr830_and_the_34401a_is_a_row(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_fake.lockin_view())
    assert texts(screen.row_parts("nameLabel")) == [f"Channel {c}" for c in CHANNELS]
    kinds = dict(zip(CHANNELS, texts(screen.row_parts("kindsLabel"))))
    assert kinds["ref"] == "Lock-in · Frequency source"
    assert kinds["sine"] == "Sine output" and kinds["aux4"] == "DC source"
    assert kinds["in3"] == "Voltmeter" and kinds["in"] == "Multimeter"


def test_the_new_channels_carry_their_limits_and_their_defaults(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_fake.lockin_view())
    assert _fields(screen, "ref") == [("Largest frequency", "Hz", "102000", "–")]
    assert _fields(screen, "sine") == [
        ("Largest jump", "mV", "", "2 mV"),
        ("Wait between steps", "s", "", "0.1 s"),
    ]
    assert _fields(screen, "aux1") == [
        ("Largest level", "V", "10.5", "–"),
        ("Largest jump", "mV", "", "1 mV"),
        ("Wait between steps", "s", "", "0.1 s"),
    ]
    assert _fields(screen, "in1") == [] and _fields(screen, "in") == []
    switch(screen, "it")
    assert _fields(screen, "ref")[0][0] == "Frequenza massima"
    assert _fields(screen, "sine")[0][0] == "Salto massimo"


def test_each_channel_reads_its_own_quantity(instruments_screen: Make) -> None:
    """The reference its frequency, the SINE OUT its amplitude, an AUX OUT its level, an AUX IN
    and the 34401A their voltage, one number each (no X, Y, R or phase)."""
    screen = ready(instruments_screen, instruments_fake.lockin_view())
    lines = {
        row.property("value"): row.part("nowLabel").property("text")
        for row in screen.rows()
        if row.part("nowLabel").shown()
    }
    assert lines == {
        "lockin1:ref": "now 1.00 kHz",
        "lockin1:sine": "now 0.500 V",
        "lockin1:aux1": "now 0.500 V",
        "lockin1:in1": "now 31.0 mV",
        "lockin1:in": "now 31.0 mV",
    }


def test_the_zero_button_says_the_sine_out_stops_at_its_floor(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_fake.lockin_view())
    button = screen.handle("header.zeroButton")
    assert button.property("enabled") is True
    centre = button.item().mapToScene(button.item().boundingRect().center()).toPoint()
    QTest.mouseMove(screen.shown.window, QPoint(0, 0))
    QTest.mouseMove(screen.shown.window, centre)
    tip = screen.handle("header.zeroFloor")
    screen.wait(lambda: tip.property("visible"), "the floor said on hover")
    assert tip.property("text") == "SINE OUT goes to 4 mV, its smallest: it cannot be 0"
    switch(screen, "it")
    assert tip.property("text").startswith("SINE OUT va a 4 mV")


def test_a_page_without_a_floor_says_nothing_about_one(
    instruments_screen: Make,
) -> None:
    screen = ready(instruments_screen, instruments_fake.lists_view())
    assert screen.handle("header.zeroFloor").property("text") == ""
