"""The bench while a run has the instruments (M6 step 10, K9): what the core would refuse
"in-run" is shown disabled and says so quietly; readings stay live; focus goes to the
bench's main item only when it sat on a control that disabled."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from nanoapp import _bench_fake as bench_fake
from nanoapp_core.live import Reason
from tests.bench_screen_support import Make, Screen, ready
from tests.bridges_support import until
from tests.item_walk import items_named

pytest_plugins = ("tests.bridges_support", "tests.bench_screen_support")

CONTROLS = (
    "channelChoice",
    "limitField",
    "warnButton",
    "setField",
    "setButton",
    "instrumentCard",
    "actionButton",
    "zeroButton",
)


def running(view: Any) -> Any:
    """The same bench while a run has its instruments, as the core says it."""
    return replace(view, lent=True, ready=False, waiting=(Reason("in-run"),))


def enabled(screen: Screen) -> dict[str, list[bool]]:
    return {
        name: [bool(h.property("enabled")) for h in screen.items(name)]
        for name in CONTROLS
    }


def bench_with_a_gap() -> Any:
    """Gate without limits (a Work-without-limits button), drain on a lost instrument
    (a Try again button), so that every control of both cards is on screen."""
    return bench_fake.attention_view()


def test_every_control_is_disabled_in_a_run_and_enabled_after(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_with_a_gap())
    before = enabled(screen)
    assert all(before[name] for name in CONTROLS), before  # each is on screen
    assert not screen.items("inRunLine")
    screen.show(running(bench_with_a_gap()), lambda: screen.items("inRunLine"), "words")
    during = enabled(screen)
    for name in CONTROLS:
        assert during[name] and not any(during[name]), (name, during[name])
    assert len(screen.items("inRunLine")) == 2  # one per channel card
    assert screen.items("inRunLine")[0].property("text") == "In a run"
    screen.show(bench_with_a_gap(), lambda: not screen.items("inRunLine"), "no words")
    assert enabled(screen) == before


def test_the_readings_stay_live_in_a_run(bench_screen: Make) -> None:
    screen = ready(bench_screen)
    base = bench_fake.view()
    screen.show(running(base), lambda: screen.items("inRunLine"))
    gate = base.roles[0]
    readings = tuple(replace(r, value=0.5) for r in gate.readings)
    screen.show(
        running(replace(base, roles=(replace(gate, readings=readings), base.roles[1])))
    )

    def values() -> list[str]:
        return [
            t.property("value")
            for t in items_named(screen.card("gate").item(), "reading")
        ]

    screen.wait(lambda: any(v.startswith("0.5") for v in values()), "the new reading")


def test_focus_goes_to_the_main_item_only_if_it_sat_on_a_disabled_control(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    screen.focus_on(screen.field(screen.card("gate").named_below("setField")))
    assert screen.focus_name() != "instrumentGrid"
    screen.show(
        running(bench_fake.view()), lambda: screen.focus_name() == "instrumentGrid"
    )
    # sat on the grid, which stays usable: nothing moves
    screen.show(bench_fake.view())
    screen.focus_on(screen.one("instrumentGrid"))
    screen.show(running(bench_fake.view()), lambda: screen.items("inRunLine"))
    assert screen.focus_name() == "instrumentGrid"


def test_a_keyboard_enter_on_the_grid_asks_nothing_in_a_run(bench_screen: Make) -> None:
    screen = ready(bench_screen)
    screen.show(running(bench_fake.view()), lambda: screen.items("inRunLine"))
    screen.focus_on(screen.one("instrumentGrid"))
    before = len(screen.live.calls)
    from PySide6.QtCore import Qt

    screen.key(Qt.Key.Key_Return)
    screen.key(Qt.Key.Key_Delete)
    screen.shown.settle()
    assert len(screen.live.calls) == before
    assert not screen.find("removeInstrumentDialog").property("opened")
    until(lambda: True)
