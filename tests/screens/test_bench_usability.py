"""The bench's usability (M6 words, step 4b): linked crumbs look like links, the next step and the checklist,
what the roles and limits say, the add-instrument sheet, the zero button, and the header buttons that never
cut."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from tests.harness.items import Handle, walk

SCHEMES = ["light", "dark"]

CRUMBS = """
    AppContentHeader {
        id: head
        width: 600
        crumbs: ["Alice", "Curves", "Runs"]
        linkedCrumbs: [0, 1]
        title: "Bench"
    }
    property color accentColour: Theme.accent
    property Item headItem: head
"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_linked_crumb_is_in_the_accent_tone_and_the_last_one_is_not(
    show_window: Callable[..., Any], scheme: str
) -> None:
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest

    shown = show_window(CRUMBS, scheme=scheme)
    QTest.mouseMove(shown.window, QPoint(500, 300))  # away from the crumbs
    QTest.mouseMove(shown.window, QPoint(300, 400))
    shown.settle()
    accent = shown.window.property("accentColour")
    head = shown.window.property("headItem")
    colours = {
        i.property("text"): i.property("color")
        for i in walk(head)
        if i.property("text") in ("Alice", "Curves", "Runs")
    }
    assert colours["Alice"] == accent
    assert colours["Curves"] == accent
    assert colours["Runs"] != accent


# --- U5, U6: the next step and the checklist ---------------------------------------------------------

from nanoapp_core.live.views import Reason  # noqa: E402

from tools.fakes import bench as bench_fake  # noqa: E402
from tests.harness.bench import BenchScreen, Make, open_add, ready  # noqa: E402
from tests.harness.screen import accessible  # noqa: E402

pytest_plugins = ("tests.bridges_support", "tests.harness.bench")


def unbound_view() -> Any:
    """Connected smu1, both roles asked for, none bound."""
    roles = (
        bench_fake.role("gate", None, limits_state="none", can_set=False),
        bench_fake.role("drain", None, limits_state="none", can_set=False),
    )
    return bench_fake.view(
        instruments=(bench_fake.instrument(in_use=False),),
        roles=roles,
        ready=False,
        next="choose-channels",
        waiting=(Reason("no-channel"),),
    )


def no_limits_view() -> Any:
    """Everything bound and connected, the gate has no limits."""
    gate = bench_fake.role(
        "gate", "smu1:a", limits=bench_fake.NO_LIMITS, limits_state="none"
    )
    return bench_fake.view(
        roles=(gate, bench_fake.role("drain", "smu1:b")),
        ready=False,
        next="",
        waiting=(Reason("no-limits", "gate"),),
    )


NEXT_CASES = [
    # view, next line, the header button, the bridge's code, steps done
    (bench_fake.empty_view, "Next: add an instrument.", "Add instrument",
     "add-instrument", [False, False, False]),
    (bench_fake.attention_view, "Next: connect smu2.", "Connect",
     "connect", [False, True, False]),
    (unbound_view, "Next: choose the channel for gate.", "Choose channel",
     "choose-channel", [True, False, False]),
    (no_limits_view, "Next: set the safety limits for gate.", "Set limits",
     "set-limits", [True, True, False]),
    (bench_fake.view, "Bench ready. Next: choose an experiment.",
     "Choose experiment", "experiments", [True, True, True]),
]  # fmt: skip


@pytest.mark.parametrize(
    ("make_view", "line", "button", "code", "steps"),
    NEXT_CASES,
    ids=[c[3] for c in NEXT_CASES],
)
def test_the_bench_says_what_to_do_next_and_the_main_button_is_that_verb(
    bench_screen: Make,
    make_view: Callable[[], Any],
    line: str,
    button: str,
    code: str,
    steps: list[bool],
) -> None:
    screen = ready(bench_screen, make_view())
    assert screen.bench.todo["code"] == code
    assert [s["done"] for s in screen.bench.steps] == steps
    assert screen.handle("header").property("subtitle") == line
    assert screen.handle("header.mainButton").property("text") == button
    assert screen.shown.warnings == []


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


def test_the_checklist_is_not_shown_on_an_empty_bench_where_the_steps_say_it(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.empty_view())
    assert not screen.handle("checklist").property("visible")
    assert screen.handle("banners.steps").property("visible")
    screen.show(
        no_limits_view(), lambda: screen.handle("checklist").property("visible")
    )
    assert screen.handle("checklist").property("visible")
    assert not screen.handle("banners.steps").property("visible")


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
            waiting=(Reason("no-channel"),),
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


def test_the_roles_line_goes_with_the_roles(bench_screen: Make) -> None:
    screen = ready(bench_screen, bench_fake.empty_view())
    assert not screen.handle("roles.need").shown()


# --- U10: limits -------------------------------------------------------------------------------
def test_the_limits_have_a_caption_and_plain_labels(bench_screen: Make) -> None:
    screen = ready(bench_screen)
    captions = [c.property("text") for c in screen.each("limitsCaption")]
    assert (
        captions
        == ["Safety limits: NanoApp refuses an experiment that asks for more."] * 2
    )
    assert [f.property("label") for f in screen.limits("gate")] == [
        "Maximum voltage",
        "Largest jump",
        "Wait between steps",
    ]


# --- U11: the add-instrument sheet -------------------------------------------------------------
def test_the_sheet_calls_the_list_model_and_explains_the_address(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.add_view())
    open_add(screen)
    assert screen.visible("popups.addSheet.driverChoice").property("label") == "Model"
    assert (
        accessible(screen.visible("popups.addSheet.driverChoice").item(), "Name")
        == "Model"
    )
    assert [
        x.property("text") for x in screen.shown_in("popups.addSheet.searched")
    ] == ["GPIB and USB instruments cannot be searched: type the address"]
    field = screen.visible("popups.addSheet.addressField")
    assert field.property("placeholderText") == "GPIB0::24::INSTR"


# --- U20: zero button and readings -------------------------------------------------------------
def test_the_zero_button_says_what_it_does_and_why_it_is_off(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    assert screen.handle("header.zeroButton").property("text") == "All outputs to 0 V"
    assert screen.handle("header.zeroButton").property("enabled")
    screen.show(
        bench_fake.empty_view(),
        lambda: not screen.handle("header.zeroButton").property("enabled"),
    )
    assert (
        screen.handle("header.zeroReason").property("text") == "No instrument connected"
    )
    assert screen.handle("header.zeroButton").property("text") == "All outputs to 0 V"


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


def test_each_channel_labels_what_is_set_and_what_is_measured(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    card = screen.card("gate")
    labels = [
        t.property("label") for t in card.part("readings").all() if t.property("label")
    ]
    assert labels == ["set", "measured"]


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
