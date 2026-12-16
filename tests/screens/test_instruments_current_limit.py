"""The current limit (compliance) on the instruments: words, and the kind's default where nothing is set."""

from __future__ import annotations

from dataclasses import replace

from nanoapp_core.live.views import LimitView
from tests.harness.instruments import Make, ready
from tests.screens.test_instruments_screen_explore import switch
from tools.fakes import instruments as instruments_fake

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")


def _view(limits: tuple[LimitView, ...]):
    """The reference instruments with `limits` on channel a of smu1."""
    view = instruments_fake.view()
    smu1 = replace(view.instruments[0], channel_limits=(("a", limits),))
    return replace(view, instruments=(smu1, *view.instruments[1:]))


def test_the_current_limit_has_its_words_in_both_languages(
    instruments_screen: Make,
) -> None:
    limits = (
        LimitView("max_voltage", "V", 25.0),
        LimitView("current_limit", "A", 2e-6),
    )
    screen = ready(instruments_screen, _view(limits))
    fields = screen.limits("smu1:a")
    assert [f.property("label") for f in fields] == [
        "Maximum voltage",
        "Current limit (compliance)",
    ]
    assert fields[1].property("unit") == "µA" and fields[1].property("text") == "2"
    switch(screen, "it")
    assert [f.property("label") for f in screen.limits("smu1:a")][1] == (
        "Limite di corrente (compliance)"
    )


def test_a_limit_with_a_default_shows_it_where_nothing_is_set(
    instruments_screen: Make,
) -> None:
    limits = (
        LimitView("max_voltage", "V", None, default=200.0),
        LimitView("current_limit", "A", None, default=1e-6),
        LimitView("max_step", "V", None),
    )
    screen = ready(instruments_screen, _view(limits))
    fields = screen.limits("smu1:a")
    assert [f.property("text") for f in fields] == ["", "", ""]  # nothing typed
    assert [f.property("placeholderText") for f in fields] == ["200 V", "1 µA", "–"]
