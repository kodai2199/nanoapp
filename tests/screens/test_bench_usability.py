"""The bench's usability (M6 words, step 4b): linked crumbs look like links, the next step and the checklist,
what the roles and limits say, the add-instrument sheet, the zero button, and the header buttons that never
cut."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from nanoapp_sdk.problem import Problem

from tests.harness.items import Handle

# --- U5, U6: the next step and the checklist ---------------------------------------------------------


from tools.fakes import bench as bench_fake  # noqa: E402
from tests.harness.bench import BenchScreen, Make, ready  # noqa: E402

pytest_plugins = ("tests.bridges_support", "tests.harness.bench")


def no_limits_view() -> Any:
    """Everything bound and connected, the gate has no limits."""
    gate = bench_fake.role(
        "gate", "smu1:a", limits=bench_fake.NO_LIMITS, limits_state="none"
    )
    return bench_fake.view(
        roles=(gate, bench_fake.role("drain", "smu1:b")),
        ready=False,
        next="",
        waiting=(Problem("no-limits", {"role": "gate"}),),
    )


def test_the_checklist_lists_three_steps_and_goes_when_all_are_done(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, no_limits_view())
    assert screen.handle("checklist").property("visible")
    assert [step(screen, n).property("text") for n in CHECKS] == [
        "1 Instruments",
        "2 Roles",
        "3 Safety limits",
    ]
    assert [step(screen, n).property("iconName") for n in CHECKS] == [
        "check",
        "check",
        "",
    ]
    screen.show(
        bench_fake.view(), lambda: not screen.handle("checklist").property("visible")
    )
    assert not screen.handle("checklist").property("visible")


CHECKS = ["checkInstruments", "checkRoles", "checkLimits"]


def step(screen: BenchScreen, name: str) -> Handle:
    """The checklist button of step `name` ("checkRoles" is the step "roles")."""
    return screen.handle("checklist.steps").where(
        step=name.removeprefix("check").lower()
    )


@pytest.mark.parametrize("how", ["mouse", "keys"])
@pytest.mark.parametrize(
    ("button", "lands_on"),
    [
        ("checkInstruments", "instrumentGrid"),
        ("checkRoles", "channelChoiceBox"),
        ("checkLimits", "limitField"),
    ],
)
def test_each_step_of_the_checklist_moves_the_focus_to_where_it_is_done(
    bench_screen: Make, button: str, lands_on: str, how: str
) -> None:
    from PySide6.QtCore import Qt

    # the gate has no limits, and the drain has no channel: every step has a place to go
    drain = bench_fake.role("drain", None, limits_state="none", can_set=False)
    gate = bench_fake.role(
        "gate", "smu1:a", limits=bench_fake.NO_LIMITS, limits_state="none"
    )
    screen = ready(
        bench_screen,
        bench_fake.view(
            roles=(gate, drain),
            ready=False,
            waiting=(Problem("no-channel"),),
        ),
    )
    assert step(screen, button).shown()
    item = step(screen, button)
    if how == "mouse":
        screen.shown.click(item.item())
    else:
        item.item().forceActiveFocus(Qt.FocusReason.TabFocusReason)
        screen.shown.settle()
        screen.key(Qt.Key.Key_Return)
    screen.shown.wait_until(
        lambda: lands_on in focus_chain(screen), f"the focus on {lands_on}"
    )


def focus_chain(screen: Any) -> list[str]:
    """The names of the focused item and the items around it."""
    names = []
    item = screen.shown.focus_item()
    while item is not None:
        names.append(item.objectName())
        item = item.parent()
    return names


# --- U9: roles say what they are for ------------------------------------------------------------
def test_the_roles_say_which_experiment_needs_them_and_the_picker_is_a_channel(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    # every role has its channel: nothing is missing, so nothing is said
    assert not screen.handle("roles.need").shown()
    screen.show(
        bench_fake.view(
            roles=(
                bench_fake.role("gate", None),
                bench_fake.role("drain", None, needed_by=("Transfer curve",)),
            )
        ),
        lambda: screen.handle("roles.need").shown(),
        "the line names both",
    )
    assert (
        screen.handle("roles.need").property("text")
        == "Transfer curve needs gate and drain: choose the channel for each."
    )
    assert screen.card("gate").property("subtitle") == "Used by Transfer curve"
    assert [c.property("label") for c in screen.each("choice")] == [
        "Channel",
        "Channel",
    ]
    screen.show(
        bench_fake.view(
            roles=(
                bench_fake.role(
                    "gate", None, needed_by=("Transfer curve", "Output curve")
                ),
                bench_fake.role("drain", "smu1:b", needed_by=("Transfer curve",)),
            )
        ),
        lambda: "Output curve" in str(screen.handle("roles.need").property("text")),
    )
    assert (
        screen.handle("roles.need").property("text")
        == "Transfer curve and Output curve need gate: choose its channel."
    )
    assert screen.card("gate").property("subtitle") == (
        "Used by Transfer curve and Output curve"
    )
    assert screen.shown.warnings == []


# --- U10: limits -------------------------------------------------------------------------------
# --- U11: the add-instrument sheet -------------------------------------------------------------
# --- U20: zero button and readings -------------------------------------------------------------
def test_the_zero_reason_shows_on_hover_of_the_off_button(
    bench_screen: Make,
) -> None:
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest

    screen = ready(bench_screen, bench_fake.empty_view())
    button = screen.handle("header.zeroButton")
    centre = button.item().mapToScene(button.item().boundingRect().center()).toPoint()
    QTest.mouseMove(screen.shown.window, QPoint(0, 0))
    QTest.mouseMove(screen.shown.window, centre)
    screen.wait(
        lambda: screen.handle("header.zeroReason").property("visible"),
        "the reason on hover",
    )


# --- the header's buttons never elide ----------------------------------------------------------
@pytest.mark.parametrize("code", ["en", "it"])
@pytest.mark.parametrize("width", [960, 1120, 1400])
@pytest.mark.parametrize(
    "make_view", [bench_fake.empty_view, bench_fake.attention_view, bench_fake.view]
)
def test_the_header_buttons_keep_their_whole_text(
    bench_screen: Make, code: str, width: int, make_view: Callable[[], Any]
) -> None:
    from tests.screens.test_bench_screen import language

    screen = ready(bench_screen, make_view())
    language(screen, code)
    window = screen.shown.window
    window.resize(width, 700)
    screen.shown.wait_until(lambda: window.width() == width, "the width")
    screen.shown.settle()
    window.grabWindow()
    shown = [
        p
        for p in ("header.zeroButton", "header.mainButton")
        if screen.handle(p).shown()
    ]
    assert shown
    for name in shown:
        button = screen.visible(name)
        assert button.width() >= button.property("implicitWidth") - 1, name
        right = button.item().mapToScene(button.item().boundingRect().topRight()).x()
        assert right <= width, name
    assert screen.shown.warnings == []
