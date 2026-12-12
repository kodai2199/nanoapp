"""The bench while a run has the instruments (M6 step 10, K9): what the core would refuse
"in-run" is shown disabled and says so quietly; readings stay live; focus goes to the
bench's main item only when it sat on a control that disabled."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from nanoapp_core.live.views import Reason

from tools.fakes import bench as bench_fake
from tests.harness.bench import BenchScreen, Make, ready
from tests.bridges_support import until
from tests.harness.items import items_named

pytest_plugins = ("tests.bridges_support", "tests.harness.bench")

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


def enabled(screen: BenchScreen) -> dict[str, list[bool]]:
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
    screen.focus_on(screen.handle("instruments.grid"))
    screen.show(running(bench_fake.view()), lambda: screen.items("inRunLine"))
    assert screen.focus_name() == "instrumentGrid"


def test_a_keyboard_enter_on_the_grid_asks_nothing_in_a_run(bench_screen: Make) -> None:
    screen = ready(bench_screen)
    screen.show(running(bench_fake.view()), lambda: screen.items("inRunLine"))
    screen.focus_on(screen.handle("instruments.grid"))
    before = len(screen.live.calls)
    from PySide6.QtCore import Qt

    screen.key(Qt.Key.Key_Return)
    screen.key(Qt.Key.Key_Delete)
    screen.shown.settle()
    assert len(screen.live.calls) == before
    assert not screen.handle("popups.dialogs.remove").property("opened")
    until(lambda: True)


def test_the_header_line_says_in_a_run_in_the_run_tone_and_goes_back(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    before = (
        screen.handle("header.status").property("status"),
        screen.handle("header.status").property("text"),
    )
    assert before[1].startswith("Ready · ")
    for lent in (running(bench_fake.view()), replace(bench_fake.view(), lent=True)):
        screen.show(lent, lambda: screen.items("inRunLine"))
        text = screen.handle("header.status").property("text")
        assert text == before[1].replace("Ready", "In a run", 1), text
        assert screen.handle("header.status").property("status") == "accent"
        screen.show(bench_fake.view(), lambda: not screen.items("inRunLine"))
        assert (
            screen.handle("header.status").property("status"),
            screen.handle("header.status").property("text"),
        ) == before


def test_a_locked_card_wears_an_in_a_run_tag_in_its_header_and_no_bare_line(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_with_a_gap())
    assert not screen.items("inRunTag")
    screen.show(running(bench_with_a_gap()), lambda: screen.items("inRunLine"))
    for role in ("gate", "drain"):
        card = screen.card(role)
        tag = card.named_below("inRunLine")
        assert tag.property("text") == "In a run"
        assert tag.property("tone") == "neutral"
        # in the header row, beside the card title: above the title's bottom, not above the picker
        picker = card.named_below("channelChoice")
        assert tag.item().mapToScene(tag.item().boundingRect().bottomLeft()).y() <= (
            picker.item().mapToScene(picker.item().boundingRect().topLeft()).y()
        )
        assert picker.property("label") == "Channel"
    shown = screen.items("instrumentCard")
    tags = screen.items("inRunTag")
    assert len(tags) == len(shown)
    assert all(t.property("text") == "In a run" for t in tags)
    screen.show(bench_with_a_gap(), lambda: not screen.items("inRunLine"))
    assert not screen.items("inRunTag")


def test_the_in_a_run_tags_and_line_fit_in_italian_at_the_smallest_width(
    bench_screen: Make,
) -> None:
    from tests.screens.test_bench_screen_long import problems

    screen = ready(bench_screen, bench_with_a_gap())
    screen.find("languageSwitch").activated.emit("it")
    until(lambda: screen.shown.bridges.language.language == "it", what="Italian")
    screen.show(running(bench_with_a_gap()), lambda: screen.items("inRunLine"))
    window = screen.shown.window
    window.resize(960, 600)
    screen.shown.wait_until(lambda: window.width() == 960, "the minimum width")
    screen.shown.settle()
    assert screen.handle("header.status").property("text").startswith("In una misura")
    assert problems(screen) == []
    assert screen.shown.warnings == []
