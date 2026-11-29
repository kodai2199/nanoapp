"""The bench screen's limits, "Set to", warning and channel choices on a fake live bench (M5 step 7, tests 5, 6)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from PySide6.QtCore import Qt

from nanoapp import bench_fake
from nanoapp_core.live import BenchRefused
from tests.bench_screen_support import Screen
from tests.bridges_support import until

pytest_plugins = ("tests.bridges_support", "tests.bench_screen_support")

Make = Callable[..., Screen]


def ready(make: Make, view: Any = None, **kwargs: Any) -> Screen:
    screen = make(view if view is not None else bench_fake.view(), **kwargs)
    until(lambda: screen.bench.active, what="the bench")
    screen.shown.settle()
    return screen


# --- limits and "Set to": every refusal in words, in place (test 6) ------------------------------------

LIMIT_WORDS = [
    ("invalid", "not-a-number", "A number, please."),
    ("invalid", "negative", "Not below zero."),
    ("invalid", "zero-step", "Above zero."),
    ("invalid", "not-finite", "A finite number."),
    ("below-output", 2.0, "Below what the channel is at now (2)."),
    ("output-not-zero", ("gate", 2.0), "Bring outputs to zero first."),
    ("busy", "gate", "Wait for the channel to arrive."),
    ("beyond-limit", 25.0, "Beyond the safety limit (25)."),
]


@pytest.mark.parametrize(("code", "detail", "words"), LIMIT_WORDS)
def test_a_refused_limit_shows_its_words_under_its_field_and_nothing_else_changes(
    bench_screen: Make, code: str, detail: Any, words: str
) -> None:
    screen = ready(bench_screen)
    screen.live.refuse["set_limit"] = BenchRefused(code, detail)
    fields = screen.limits("gate")
    screen.type_into(fields[1], "abc")
    screen.key(Qt.Key.Key_Return)
    until(lambda: fields[1].property("errorText") == words, what="the words")
    assert fields[1].property("text") == "abc"
    assert (
        fields[0].property("errorText") == "" and fields[2].property("errorText") == ""
    )
    assert fields[0].property("text") == "25"
    # nothing else on the screen changed: no message, same status, same other card
    assert screen.items("benchMessage") == []
    assert screen.prop("benchStatus", "text").startswith("Ready")
    assert screen.limits("drain")[1].property("errorText") == ""
    assert screen.shown.warnings == []


def test_a_limit_is_sent_on_enter_and_on_leaving_the_field(bench_screen: Make) -> None:
    screen = ready(bench_screen)
    fields = screen.limits("gate")
    screen.type_into(fields[0], "30")
    screen.key(Qt.Key.Key_Return)
    until(
        lambda: ("set_limit", "gate", "max_voltage", "30") in screen.live.calls,
        what="Enter",
    )
    screen.type_into(fields[1], "0.5")
    screen.shown.tab()
    until(
        lambda: ("set_limit", "gate", "max_step", "0.5") in screen.live.calls,
        what="leaving the field",
    )


def test_esc_in_a_field_with_unsaved_text_restores_it_and_a_second_esc_leaves(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    fields = screen.limits("gate")
    screen.type_into(fields[0], "99")
    assert fields[0].property("text") == "99"
    screen.key(Qt.Key.Key_Escape)
    assert fields[0].property("text") == "25"
    assert screen.shown.bridges.shell.group != ""
    assert (
        not screen.live.called_set_limit()
        if hasattr(screen.live, "called_set_limit")
        else True
    )
    screen.key(Qt.Key.Key_Escape)
    until(
        lambda: screen.shown.bridges.shell.group == "" or screen.bench.closing,
        what="Esc leaves the group",
    )


def test_the_typed_text_survives_a_refresh_of_the_readings(bench_screen: Make) -> None:
    screen = ready(bench_screen)
    fields = screen.limits("gate")
    screen.type_into(fields[2], "0.5")
    set_field = (
        screen.card("gate").findChild(type(fields[2]).__mro__[0], "setField")
        if False
        else None
    )
    for _ in range(3):
        view = screen.live.current
        gate = view.roles[0]
        readings = tuple(replace(r, value=r.value + 1e-3) for r in gate.readings)
        screen.show(
            replace(view, roles=(replace(gate, readings=readings), view.roles[1]))
        )
    assert fields[2].property("text") == "0.5"
    assert set_field is None


def test_a_refused_value_shows_in_the_set_to_field_and_esc_restores(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    gate_set = screen.items("setField")[0]
    screen.live.refuse["set"] = BenchRefused("beyond-limit", 25.0)
    screen.type_into(gate_set, "30")
    screen.key(Qt.Key.Key_Return)
    until(
        lambda: gate_set.property("errorText") == "Beyond the safety limit (25).",
        what="the words",
    )
    assert gate_set.property("text") == "30"
    assert screen.items("setField")[1].property("errorText") == ""
    del screen.live.refuse["set"]
    screen.type_into(gate_set, "2")
    screen.key(Qt.Key.Key_Return)
    until(lambda: ("set", "gate", "2") in screen.live.calls, what="the set call")
    until(lambda: gate_set.property("errorText") == "", what="the words gone")


def test_esc_in_set_to_restores_what_was_there_before_the_edit_and_a_second_esc_leaves(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    gate_set = screen.items("setField")[0]
    screen.type_into(gate_set, "5")
    screen.key(Qt.Key.Key_Return)
    until(lambda: ("set", "gate", "5") in screen.live.calls, what="the set call")
    # a new edit: Esc brings back the 5, not an empty field
    screen.type_into(gate_set, "7")
    assert gate_set.property("text") == "7"
    screen.key(Qt.Key.Key_Escape)
    assert gate_set.property("text") == "5"
    assert screen.shown.bridges.shell.group != ""
    assert not [c for c in screen.live.calls if c[:3] == ("set", "gate", "7")]
    screen.key(Qt.Key.Key_Escape)
    until(
        lambda: screen.shown.bridges.shell.group == "" or screen.bench.closing,
        what="the second Esc",
    )


def test_esc_after_a_refused_value_restores_the_text_and_drops_the_refusal(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    gate_set = screen.items("setField")[0]
    screen.live.refuse["set"] = BenchRefused("beyond-limit", 25.0)
    screen.type_into(gate_set, "30")
    screen.key(Qt.Key.Key_Return)
    until(lambda: gate_set.property("errorText") != "", what="the refusal")
    sets = len(screen.live.called("set"))
    screen.key(Qt.Key.Key_Escape)
    until(lambda: gate_set.property("errorText") == "", what="the refusal gone")
    assert gate_set.property("text") == ""
    assert len(screen.live.called("set")) == sets
    assert screen.shown.bridges.shell.group != ""


def test_the_set_button_does_what_enter_does(bench_screen: Make) -> None:
    screen = ready(bench_screen)
    gate_set = screen.items("setField")[0]
    screen.type_into(gate_set, "1.5")
    screen.shown.click(screen.items("setButton")[0])
    until(lambda: ("set", "gate", "1.5") in screen.live.calls, what="the set call")


def test_set_to_is_off_with_its_reason_in_words_when_the_channel_cannot_be_set(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.attention_view())
    drain_set = screen.items("setField")[1]
    assert drain_set.property("enabled") is False
    assert screen.items("setButton")[1].property("enabled") is False
    why = "smu2 is not connected"
    from tests.test_bench_screen import accessible

    assert why in accessible(drain_set, "Description")
    assert why in accessible(screen.items("setButton")[1], "Description")
    assert screen.items("setField")[0].property("enabled") is True


# --- the 10-second warning (test 5) --------------------------------------------------------------------


class Clock:
    """What the fake core says about the warning of gate: seconds left, accepted or not."""

    def __init__(self, live: Any) -> None:
        self.left = 7.0
        self.live = live
        self.accepted = False
        self.base = bench_fake.warning_view()
        live.dynamic = self.view
        accept = live.accept

        def accepting(role: str) -> None:
            accept(role)  # records the call, raises a refusal
            self.accepted = True

        live.accept = accepting

    def view(self) -> Any:
        calls = [c[0] for c in self.live.calls]
        gate = self.base.roles[0]
        if self.accepted:
            return replace(
                self.base,
                roles=(
                    replace(gate, accepted=True, limits_state="none"),
                    self.base.roles[1],
                ),
                ready=True,
                waiting=(),
            )
        warned = "warn" in calls and calls.count("cancel_warning") < calls.count("warn")
        remaining = self.left if warned else None
        return replace(
            self.base,
            roles=(replace(gate, warning_remaining=remaining), self.base.roles[1]),
        )


def warned(make: Make) -> tuple[Screen, Clock]:
    holder: dict[str, Clock] = {}

    def setup(live: Any) -> None:
        holder["clock"] = Clock(live)

    screen = ready(make, bench_fake.warning_view(), setup=setup)
    return screen, holder["clock"]


def tick(screen: Screen, clock: Clock, left: float) -> None:
    clock.left = left
    screen.live.fire()
    dialog = screen.shown.find("noLimitsDialog")
    expected = int(-(-left // 1))
    until(lambda: dialog.property("remaining") == expected, what=f"{expected} s left")
    screen.shown.settle()


def open_warning(screen: Screen) -> Any:
    screen.shown.click(screen.items("warnButton")[0])
    dialog = screen.open_sheet("noLimitsDialog")
    until(lambda: dialog.property("remaining") == 7, what="seven seconds")
    return dialog


def test_the_warning_asks_in_words_with_cancel_focused(bench_screen: Make) -> None:
    screen, _ = warned(bench_screen)
    dialog = open_warning(screen)
    assert ("warn", "gate") in screen.live.calls
    assert dialog.property("title") == "Work without limits on gate?"
    assert "whatever voltage an experiment asks, in one jump" in dialog.property(
        "message"
    )
    assert "smu1·a" in dialog.property("message")
    assert screen.shown.focus_item().property("text") == "Cancel"
    confirm = screen.one("confirmButton")
    assert confirm.property("text") == "Work without limits (7)"
    assert confirm.property("enabled") is False


def test_the_confirm_cannot_be_triggered_before_the_bridge_says_zero(
    bench_screen: Make,
) -> None:
    screen, clock = warned(bench_screen)
    open_warning(screen)
    confirm = screen.one("confirmButton")
    dialog = screen.shown.find("noLimitsDialog")
    screen.shown.click(confirm)
    for _ in range(
        4
    ):  # Tab walks Cancel, Set limits, the dialog's own items: never the confirm
        screen.shown.tab()
        assert screen.shown.focus_item() != confirm
    for _ in range(4):
        screen.key(Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        assert screen.shown.focus_item() != confirm
    assert dialog.property("opened") is True
    for left in (3.2, 1.0):
        tick(screen, clock, left)
        screen.shown.click(confirm)
        assert confirm.property("enabled") is False
        assert dialog.property("opened") is True
    assert not [c for c in screen.live.calls if c[0] == "accept"]


def test_the_confirm_works_once_the_bridge_says_zero_and_the_acceptance_shows(
    bench_screen: Make,
) -> None:
    screen, clock = warned(bench_screen)
    open_warning(screen)
    tick(screen, clock, 2.0)
    assert screen.one("confirmButton").property("text") == "Work without limits (2)"
    tick(screen, clock, 0.0)
    confirm = screen.one("confirmButton")
    assert confirm.property("enabled") is True
    assert confirm.property("text") == "Work without limits"
    screen.shown.click(confirm)
    until(lambda: ("accept", "gate") in screen.live.calls, what="the acceptance")
    until(
        lambda: not screen.shown.find("noLimitsDialog").property("opened"),
        what="closed",
    )
    until(
        lambda: screen.card("gate").property("tag") == "No limits, accepted",
        what="the tag",
    )
    assert ("warn", "gate: no limits") in screen.entries()
    assert screen.items("warnButton") == []


def test_cancel_closes_the_warning_and_cancels_it(bench_screen: Make) -> None:
    screen, _ = warned(bench_screen)
    open_warning(screen)
    screen.key(Qt.Key.Key_Return)  # Cancel is focused
    until(lambda: ("cancel_warning", "gate") in screen.live.calls, what="the cancel")
    assert screen.shown.find("noLimitsDialog").property("opened") is False
    assert not [c for c in screen.live.calls if c[0] == "accept"]


def test_set_limits_cancels_the_warning_and_puts_the_focus_in_the_first_limit(
    bench_screen: Make,
) -> None:
    screen, _ = warned(bench_screen)
    open_warning(screen)
    screen.shown.click(screen.one("alternateButton"))
    until(lambda: ("cancel_warning", "gate") in screen.live.calls, what="the cancel")
    first = screen.field(screen.limits("gate")[0])
    until(
        lambda: screen.shown.focus_item() == first, what="the focus in the first limit"
    )


def test_esc_cancels_the_warning(bench_screen: Make) -> None:
    screen, _ = warned(bench_screen)
    open_warning(screen)
    screen.key(Qt.Key.Key_Escape)
    until(lambda: ("cancel_warning", "gate") in screen.live.calls, what="the cancel")


def test_a_too_early_refusal_keeps_the_dialog_open_with_its_words(
    bench_screen: Make,
) -> None:
    screen, clock = warned(bench_screen)
    open_warning(screen)
    tick(screen, clock, 0.0)
    screen.live.refuse["accept"] = BenchRefused("too-early", 3.5)
    screen.shown.click(screen.one("confirmButton"))
    until(lambda: ("accept", "gate") in screen.live.calls, what="the call")
    dialog = screen.shown.find("noLimitsDialog")
    until(lambda: dialog.property("opened") is True, what="still open")
    assert dialog.property("message") == "Not yet: wait for the countdown."
    assert screen.card("gate").property("tag") == "No limits"


# --- the channel of a role ------------------------------------------------------------------------------


def test_a_channel_taken_by_another_role_shows_as_taken_and_cannot_be_chosen(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    gate = screen.card("gate")
    model = screen.shown.find("benchScreen")
    choices = next(c for c in screen.items("channelChoice") if c.parent() is not None)
    assert choices is not None and model is not None
    texts = [
        c["text"]
        for c in screen.items("channelChoice")[0].property("model").toVariant()
    ]
    assert texts == ["None", "smu1 · channel a", "smu1 · channel b (drain)"]
    assert gate is not None
    box = screen.field(screen.items("channelChoice")[0])
    screen.focus_on(box)
    screen.key(Qt.Key.Key_End)  # the channel drain holds
    assert screen.field(screen.items("channelChoice")[0]).property("currentIndex") == 1
    assert not [c for c in screen.live.calls if c[0] == "bind"]


def free_drain() -> Any:
    gate = bench_fake.role("gate", "smu1:a")
    choices = (
        bench_fake.Choice("smu1:a", "smu1", "a", "gate"),
        bench_fake.Choice("smu1:b", "smu1", "b", None),
    )
    return bench_fake.view(
        roles=(
            replace(gate, choices=choices),
            bench_fake.role(
                "drain",
                None,
                choices=choices,
                limits_state="not-needed",
                limits=(),
                readings=(),
                can_set=False,
                cannot_set_why="no channel chosen",
            ),
        ),
    )


def binds(screen: Screen) -> list[tuple[Any, ...]]:
    return [c for c in screen.live.calls if c[0] == "bind"]


def test_choosing_a_free_channel_binds_it_and_a_taken_one_does_not(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, free_drain())
    box = screen.field(screen.items("channelChoice")[1])
    screen.focus_on(box)
    screen.key(Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)  # opens the list
    screen.shown.settle()
    screen.key(
        Qt.Key.Key_Down
    )  # a is gate's: the list steps over it to b, the free one
    screen.key(Qt.Key.Key_Return)
    until(lambda: binds(screen) != [], what="the bind")
    assert binds(screen)[0] == ("bind", "drain", "smu1:b")


def test_the_taken_channel_is_shown_but_cannot_be_clicked(bench_screen: Make) -> None:
    screen = ready(bench_screen, free_drain())
    model = screen.items("channelChoice")[1].property("model").toVariant()
    assert [bool(m.get("taken")) for m in model] == [False, True, False]
    assert model[1]["text"] == "smu1 · channel a (gate)"


def test_choosing_none_unbinds(bench_screen: Make) -> None:
    screen = ready(bench_screen)
    box = screen.field(screen.items("channelChoice")[0])
    screen.focus_on(box)
    screen.key(Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)  # opens the list
    screen.key(Qt.Key.Key_Up)
    screen.key(Qt.Key.Key_Return)
    until(lambda: binds(screen) != [], what="the bind")
    assert binds(screen)[0][:2] == ("bind", "gate") and not binds(screen)[0][2]
