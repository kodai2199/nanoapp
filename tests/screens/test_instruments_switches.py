"""M9.2 A3: a driver's switch is drawn on its channel's card, with its help under it."""

from __future__ import annotations

from dataclasses import replace

from nanoapp_core.live.views import SwitchView
from tests.harness.instruments import Make, ready
from tools.fakes import instruments as instruments_fake

pytest_plugins = ("tests.bridges_support", "tests.harness.instruments")

LABEL = "Stop a run if this output switches off"
HELP = "Asks the instrument on every reading whether the output is still on."


def test_switch_drawn_with_help(instruments_screen: Make) -> None:
    view = instruments_fake.view()
    option = SwitchView("output_check", LABEL, HELP, True, False)
    smu1 = replace(view.instruments[0], channel_switches=(("a", (option,)),))
    screen = ready(
        instruments_screen, replace(view, instruments=(smu1, *view.instruments[1:]))
    )
    (drawn,) = screen.switches("smu1:a")
    assert drawn.part("toggle").property("label") == LABEL
    assert drawn.part("toggle").property("checked") is True
    assert drawn.part("note").property("text") == HELP
    assert screen.switches("smu1:b") == []
