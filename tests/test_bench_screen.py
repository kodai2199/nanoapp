"""The bench screen on a fake live bench: what each state shows (M5 step 7, tests 1 and 2)."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import replace

import pytest

from nanoapp import _bench_fake as bench_fake
from nanoapp_core.live import NotSafe, Reason, ZeroView
from tests.bench_screen_support import Make, Screen, accessible, ready
from tests.bridges_support import until
from tests.test_screens import box

pytest_plugins = ("tests.bridges_support", "tests.bench_screen_support")


READY = "Ready · gate smu1·a, drain smu1·b · limits set"
SMU1 = ("ok", "smu1 connected · Simulated")


def two_lost() -> object:
    base = bench_fake.attention_view()
    third = replace(base.instruments[1], name="smu3", address="SIM::8")
    return replace(
        base,
        instruments=base.instruments + (third,),
        waiting=(Reason("not-connected", "smu2"), Reason("not-connected", "smu3")),
    )


# name, view, status text, main action (a ready bench points on to the experiments), zero button enabled, status line entries
STATES = [
    ("ready", bench_fake.view, READY, "Choose experiment", True, [SMU1]),
    (
        "attention",
        bench_fake.attention_view,
        "Not ready · 1 instrument not reachable · gate has no limits",
        "Connect",
        True,
        [SMU1, ("bad", "smu2 not reachable · Simulated")],
    ),
    (
        "two lost",
        two_lost,
        "Not ready · 2 instruments not reachable",
        "Connect",
        True,
        [
            SMU1,
            ("bad", "smu2 not reachable · Simulated"),
            ("bad", "smu3 not reachable · Simulated"),
        ],
    ),
    (
        "empty",
        bench_fake.empty_view,
        "Not ready · no instrument",
        "Add instrument",
        False,
        [],
    ),
    (
        "missing",
        bench_fake.missing_view,
        "Not ready · no instrument · gate: smu9 is not on this PC",
        "Add instrument",
        False,
        [],
    ),
    (
        "accepted",
        bench_fake.accepted_view,
        "Ready · gate smu1·a, drain smu1·b · gate without limits",
        "Choose experiment",
        True,
        [SMU1, ("warn", "gate: no limits, accepted")],
    ),
    (
        "walking",
        bench_fake.walking_view,
        "Ready · gate at 0.800 V · gate smu1·a, drain smu1·b · limits set",
        "Choose experiment",
        True,
        [SMU1, ("warn", "gate at 0.800 V")],
    ),
    (
        "warning",
        bench_fake.warning_view,
        "Not ready · gate has no limits",
        "Set limits",
        True,
        [SMU1],
    ),
]


@pytest.mark.parametrize(
    ("view", "status", "main", "zero", "entries"),
    [s[1:] for s in STATES],
    ids=[s[0] for s in STATES],
)
def test_each_state_shows_its_header_main_action_and_status_line(
    bench_screen: Make,
    view: Callable[[], object],
    status: str,
    main: str | None,
    zero: bool,
    entries: list[tuple[str, str]],
) -> None:
    screen = ready(bench_screen, view())
    assert screen.prop("benchStatus", "text") == status
    if main is None:
        assert screen.items("mainButton") == []
    else:
        assert screen.prop("mainButton", "text") == main
    assert screen.prop("zeroButton", "text") == "All outputs to 0 V"
    assert screen.prop("zeroButton", "enabled") is zero
    assert screen.entries() == entries
    if not entries:
        assert screen.prop("statusLine", "stateText") == "No instruments in use"
    assert screen.shown.warnings == []


def test_the_header_status_has_a_dot_that_says_how_things_are(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.view())
    assert screen.prop("benchStatus", "status") == "ok"
    screen.show(bench_fake.attention_view())
    assert screen.prop("benchStatus", "status") == "warn"


def test_the_ready_bench_shows_its_instruments_channels_and_limits(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.view())
    card = screen.instrument("smu1")
    assert card.property("tag") == "Simulated"
    assert card.property("statusText") == "Connected"
    assert card.property("description") == "Simulated source meter"
    assert [c.property("title") for c in screen.items("channelCard")] == [
        "gate",
        "drain",
    ]
    gate, drain = screen.card("gate"), screen.card("drain")
    assert gate.property("subtitle") == "Used by Transfer curve"
    assert (
        gate.property("tag") == "Limits set" and gate.property("tagTone") == "success"
    )
    assert [f.property("text") for f in screen.limits("gate")] == ["25", "1", "0.01"]
    # the reference's values
    assert [f.property("text") for f in screen.limits("drain")] == ["1", "0.1", "0.01"]
    assert [f.property("label") for f in screen.limits("gate")] == [
        "Maximum voltage",
        "Largest jump",
        "Wait between steps",
    ]
    assert [f.property("unit") for f in screen.limits("gate")] == ["V", "V", "s"]
    assert drain.property("tag") == "Limits set"
    assert [x.property("text") for x in screen.items("liveLine")] == [
        "live · 13:02:14",
        "live · 13:02:14",
    ]
    assert screen.items("warnButton") == []
    assert [b.property("text") for b in screen.items("setButton")] == ["Set", "Set"]


def test_the_three_limit_fields_of_a_card_are_a_third_each(bench_screen: Make) -> None:
    screen = ready(bench_screen, bench_fake.view())
    for role in ("gate", "drain"):
        fields = screen.limits(role)
        widths = [round(f.width()) for f in fields]
        assert len(widths) == 3 and max(widths) - min(widths) <= 1, (role, widths)
        # a third of the row, not of the content of the labels
        assert abs(widths[0] * 3 + 2 * 8 - screen.card(role).width()) < 80


def test_a_role_without_limits_says_so_and_offers_to_work_without(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.attention_view())
    gate = screen.card("gate")
    assert gate.property("tag") == "No limits" and gate.property("tagTone") == "warning"
    assert [f.property("text") for f in screen.limits("gate")] == ["", "", ""]
    assert all(f.property("warn") is True for f in screen.limits("gate"))
    assert len(screen.items("warnButton")) == 1
    assert screen.prop("warnButton", "text") == "Work without limits…"


def test_an_accepted_role_shows_it_on_its_card_and_in_the_status_line(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.accepted_view())
    assert screen.card("gate").property("tag") == "No limits, accepted"
    assert screen.items("warnButton") == []
    assert all(f.property("warn") is False for f in screen.limits("gate"))
    assert ("warn", "gate: no limits, accepted") in screen.entries()


def test_an_instrument_that_cannot_be_reached_says_why_whole(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.attention_view())
    card = screen.instrument("smu2")
    reason = "Not reachable: nothing answers at SIM::7"
    assert card.property("statusText") == reason
    assert card.property("actionText") == "Try again"
    assert reason in accessible(card, "Description")
    dot = card.with_text(reason, objectName="instrumentStatus")
    tip = dot.object_below("instrumentStatusTip")
    assert tip.property("text") == reason
    assert tip.property("visible") is False
    screen.shown.hover(dot)
    screen.shown.wait_until(
        lambda: tip.property("visible") is True, "the tooltip with the whole reason"
    )


def test_a_long_instrument_name_elides_before_the_menu_button(
    bench_screen: Make,
) -> None:
    name = "an-instrument-with-a-very-long-name-of-sixty-characters-x"[:60]
    view = bench_fake.view(instruments=(bench_fake.instrument(name=name),))
    screen = ready(bench_screen, view)
    card = screen.instrument(name)
    more = card.named_below("moreButton")
    label = card.with_text(name, role="card")
    assert label.rect_in(card).right() <= more.rect_in(card).left()


def test_the_body_without_an_instrument_shows_the_steps_and_the_dashed_card(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.empty_view())
    assert len(screen.items("benchSteps")) == 1
    assert screen.items("channelCard") == [] and screen.items("instrumentCard") == []
    assert len(screen.items("addInstrumentCard")) == 1
    assert screen.prop("mainButton", "text") == "Add instrument"


def test_with_no_driver_the_body_explains_and_offers_the_simulated_ones(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.nodriver_view(), simulated=False)
    assert len(screen.items("noDriver")) == 1
    assert screen.items("benchSteps") == []
    button = screen.one("showSimulated")
    assert button.property("text") == "Show simulated instruments"
    assert screen.shown.bridges.settings.showSimulated is False
    screen.shown.click(button)
    until(lambda: screen.shown.bridges.settings.showSimulated)


def test_with_simulated_instruments_on_and_no_driver_there_is_no_button(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.nodriver_view(), simulated=True)
    assert len(screen.items("noDriver")) == 1
    assert screen.items("showSimulated") == []


def test_a_role_bound_to_an_instrument_this_pc_lacks_says_so(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.missing_view())
    assert screen.prop("missingLine", "text") == "smu9 is not on this PC"
    assert screen.items("warnButton") == []
    assert screen.card("drain").property("tag") == ""


def test_a_damaged_file_is_shown_first_with_where_its_copy_is(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.problem_view())
    text = screen.prop("benchProblem", "text")
    assert "bench.toml.damaged" in text and "could not be read" in text


def test_a_walking_role_says_where_it_goes_and_offers_to_stop(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.walking_view())
    gate = screen.card("gate")
    lines = [x.property("text") for x in screen.items("liveLine")]
    assert lines[0] == "going to 2 V · about 4 s"
    buttons = [b.property("text") for b in screen.items("setButton")]
    assert buttons == ["Stop", "Set"]
    screen.shown.click(screen.items("setButton")[0])
    until(lambda: ("stop", "gate") in screen.live.calls, what="Stop")
    assert gate is not None


def test_the_bench_that_is_opening_shows_a_quiet_line_and_no_cards(
    bench_screen: Make,
) -> None:
    gate = threading.Event()

    def hold(live) -> None:
        live.open_gate = gate

    screen = bench_screen(bench_fake.view(), setup=hold)
    try:
        until(lambda: screen.bench.opening, what="opening")
        screen.shown.settle()
        assert screen.prop("benchStatus", "text") == "Opening the bench…"
        assert screen.prop("benchStatus", "status") == "busy"
        assert len(screen.items("openingLine")) == 1
        assert (
            screen.items("instrumentCard") == [] and screen.items("channelCard") == []
        )
        assert screen.items("mainButton") == []
        assert screen.shown.warnings == []
    finally:
        gate.set()
    until(lambda: screen.bench.active, what="the bench")
    assert screen.items("openingLine") == []


def test_outputs_to_zero_shows_busy_and_is_disabled_while_it_runs(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.view())
    button = screen.one("zeroButton")
    assert button.property("enabled") is True and button.property("busy") is False
    screen.shown.click(button)
    until(lambda: ("zero",) in screen.live.calls, what="the zero call")
    screen.show(bench_fake.view(zero=ZeroView("running")))
    assert screen.prop("zeroButton", "busy") is True
    assert screen.prop("zeroButton", "enabled") is False
    screen.show(bench_fake.view(zero=ZeroView("idle")))
    assert screen.prop("zeroButton", "busy") is False


def test_a_zero_that_failed_lists_the_channels_with_try_again(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.view())
    failed = bench_fake.view(zero=ZeroView("failed", bench_fake.stuck_notes()))
    screen.show(failed)
    message = screen.prop("notSafeMessage", "text")
    # the gate was lost and its instrument answers again (C2): the banner says so and offers the zero
    assert "drain" in message and "smu1 is back." in message
    assert screen.prop("notSafeAction", "text") == "All outputs to 0 V"
    # nothing lost, only a zero that failed: the plain "Try again"
    both = (NotSafe("gate", "smu1:a", "failed"), NotSafe("drain", "smu1:b", "failed"))
    screen.show(bench_fake.view(zero=ZeroView("failed", both)))
    message = screen.prop("notSafeMessage", "text")
    assert "gate" in message and "drain" in message and "is back" not in message
    assert screen.prop("notSafeAction", "text") == "Try again"


# --- F1: the frame never moves ---------------------------------------------------------------------


def frame(screen: Screen) -> tuple:
    app = screen.shown
    return (
        box(app.find("sidebar")),
        box(app.find("benchHeader")),
        box(app.find("statusLine")),
    )


def test_the_frame_is_the_same_in_every_state(bench_screen: Make) -> None:
    screen = ready(bench_screen, bench_fake.view())
    reference = frame(screen)
    views = [
        ("attention", bench_fake.attention_view()),
        ("empty", bench_fake.empty_view()),
        ("nodriver", bench_fake.nodriver_view()),
        ("missing", bench_fake.missing_view()),
        ("accepted", bench_fake.accepted_view()),
        ("walking", bench_fake.walking_view()),
        ("warning", bench_fake.warning_view()),
        ("problem", bench_fake.problem_view()),
        ("two lost", two_lost()),
        ("zeroing", bench_fake.view(zero=ZeroView("running"))),
        ("ready", bench_fake.view()),
    ]
    for label, view in views:
        screen.show(view)
        assert frame(screen) == reference, label
    assert screen.shown.warnings == []


def test_the_frame_is_the_same_with_every_overlay_open(bench_screen: Make) -> None:
    from PySide6.QtCore import Qt

    screen = ready(bench_screen, bench_fake.attention_view())
    reference = frame(screen)
    app = screen.shown

    def check(label: str) -> None:
        app.settle()
        assert frame(screen) == reference, label

    for sheet, opener in (
        ("addInstrumentSheet", lambda: screen.ctrl(Qt.Key.Key_I)),
        ("settingsSheet", lambda: screen.ctrl(Qt.Key.Key_Comma)),
        ("finder", lambda: screen.ctrl(Qt.Key.Key_K)),
    ):
        opener()
        screen.open_sheet(sheet)
        check(sheet)
        screen.key(Qt.Key.Key_Escape)
        app.wait_until(
            lambda sheet=sheet: not app.find(sheet).property("opened"), sheet
        )
    screen.shown.click(screen.items("warnButton")[0])
    screen.open_sheet("noLimitsDialog")
    check("noLimitsDialog")
    screen.key(Qt.Key.Key_Escape)
    # not visible, not just not opened: a dialog gives the focus back to its opener when it has
    # finished closing, and that must come before the test moves the focus itself
    app.wait_until(lambda: not app.find("noLimitsDialog").property("visible"), "closed")
    screen.focus_on(screen.items("instrumentGrid")[0])
    screen.key(Qt.Key.Key_Menu)
    screen.open_sheet("instrumentMenu")
    check("instrumentMenu")
    screen.key(Qt.Key.Key_Escape)
    assert app.warnings == []
