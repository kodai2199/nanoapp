"""The bench screen on a fake live bench: what each state shows (M5 step 7, tests 1 and 2)."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import replace
from typing import Any, NamedTuple

import pytest
from nanoapp_core.errors import Refused
from nanoapp_core.live.views import NotSafe, ZeroView
from PySide6.QtCore import Qt

from tests.harness.bench import BenchScreen, Make, ready, searches
from tests.harness.screen import accessible, fits
from tests.bridges_support import until
from tests.harness.items import checked, Handle, walk
from tests.screens.test_screens import box
from tools.fakes import bench as bench_fake
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support", "tests.harness.bench")


READY = "Ready · limits set"
SMU1 = ("ok", "smu1 connected · Simulated")


def two_lost() -> object:
    base = bench_fake.attention_view()
    third = replace(base.instruments[1], name="smu3", address="SIM::8")
    return replace(
        base,
        instruments=base.instruments + (third,),
        waiting=(
            Problem("not-connected", {"instrument": "smu2"}),
            Problem("not-connected", {"instrument": "smu3"}),
        ),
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
        "Ready · gate without limits",
        "Choose experiment",
        True,
        [SMU1, ("warn", "gate: no limits, accepted")],
    ),
    (
        "walking",
        bench_fake.walking_view,
        "Ready · gate at 0.800 V · limits set",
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
    assert screen.handle("header.status").property("text") == status
    if main is None:
        assert not screen.handle("header.mainButton").shown()
    else:
        assert screen.handle("header.mainButton").property("text") == main
    assert screen.handle("header.zeroButton").property("text") == "All outputs to 0 V"
    assert screen.handle("header.zeroButton").property("enabled") is zero
    assert screen.entries() == entries
    if not entries:
        assert (
            screen.handle("shell.statusLine").property("stateText")
            == "No instruments in use"
        )
    assert screen.shown.warnings == []


def test_the_header_status_has_a_dot_that_says_how_things_are(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.view())
    assert screen.handle("header.status").property("status") == "ok"
    screen.show(bench_fake.attention_view())
    assert screen.handle("header.status").property("status") == "warn"


def test_the_ready_bench_shows_its_instruments_channels_and_limits(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.view())
    card = screen.instrument("smu1")
    assert card.property("tag") == "Simulated"
    assert card.property("statusText") == "Connected"
    assert card.property("description") == "Simulated source meter"
    assert [c.property("title") for c in screen.shown_in("roles.roleCards")] == [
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
    assert [x.property("text") for x in screen.each("liveLine")] == [
        "live · 13:02:14",
        "live · 13:02:14",
    ]
    assert screen.each("warnButton") == []
    assert [b.property("text") for b in screen.each("setButton")] == ["Set", "Set"]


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
    assert len(screen.each("warnButton")) == 1
    assert screen.each("warnButton")[0].property("text") == "Work without limits…"


def test_an_accepted_role_shows_it_on_its_card_and_in_the_status_line(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.accepted_view())
    assert screen.card("gate").property("tag") == "No limits, accepted"
    assert screen.each("warnButton") == []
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
    assert screen.handle("banners.steps").shown()
    assert screen.shown_in("roles.roleCards") == [] and screen.instrument_cards() == []
    assert screen.handle("instruments.tile").shown()
    assert screen.handle("header.mainButton").property("text") == "Add instrument"


def test_with_no_driver_the_body_explains_and_offers_the_simulated_ones(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.nodriver_view(), simulated=False)
    assert screen.handle("banners.noDriverState").shown()
    assert not screen.handle("banners.steps").shown()
    button = screen.handle("banners.showSimulated")
    assert button.property("text") == "Show simulated instruments"
    assert screen.shown.bridges.settings.snapshot["showSimulated"] is False
    screen.shown.click(button)
    until(lambda: screen.shown.bridges.settings.snapshot["showSimulated"])


def test_with_simulated_instruments_on_and_no_driver_there_is_no_button(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.nodriver_view(), simulated=True)
    assert screen.handle("banners.noDriverState").shown()
    assert not screen.handle("banners.showSimulated").shown()


def test_a_role_bound_to_an_instrument_this_pc_lacks_says_so(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.missing_view())
    assert screen.each("missingLine")[0].property("text") == "smu9 is not on this PC"
    assert screen.each("warnButton") == []
    assert screen.card("drain").property("tag") == ""


def test_a_damaged_file_is_shown_first_with_where_its_copy_is(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.problem_view())
    text = screen.shown_in("banners.problems")[0].property("text")
    assert "bench.toml.damaged" in text and "could not be read" in text


def test_a_walking_role_says_where_it_goes_and_offers_to_stop(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.walking_view())
    gate = screen.card("gate")
    lines = [x.property("text") for x in screen.each("liveLine")]
    assert lines[0] == "going to 2 V · about 4 s"
    buttons = [b.property("text") for b in screen.each("setButton")]
    assert buttons == ["Stop", "Set"]
    screen.shown.click(screen.each("setButton")[0])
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
        assert screen.handle("header.status").property("text") == "Opening the bench…"
        assert screen.handle("header.status").property("status") == "busy"
        assert screen.handle("banners.openingLine").shown()
        assert (
            screen.instrument_cards() == [] and screen.shown_in("roles.roleCards") == []
        )
        assert not screen.handle("header.mainButton").shown()
        assert screen.shown.warnings == []
    finally:
        gate.set()
    until(lambda: screen.bench.active, what="the bench")
    assert not screen.handle("banners.openingLine").shown()


def test_outputs_to_zero_shows_busy_and_is_disabled_while_it_runs(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.view())
    button = screen.handle("header.zeroButton")
    assert button.property("enabled") is True and button.property("busy") is False
    screen.shown.click(button)
    until(lambda: ("zero",) in screen.live.calls, what="the zero call")
    screen.show(bench_fake.view(zero=ZeroView("running")))
    assert screen.handle("header.zeroButton").property("busy") is True
    assert screen.handle("header.zeroButton").property("enabled") is False
    screen.show(bench_fake.view(zero=ZeroView("idle")))
    assert screen.handle("header.zeroButton").property("busy") is False


def test_a_zero_that_failed_lists_the_channels_with_try_again(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.view())
    failed = bench_fake.view(zero=ZeroView("failed", bench_fake.stuck_notes()))
    screen.show(failed)
    message = screen.handle("banners.notSafeMessage").property("text")
    # the gate was lost and its instrument answers again (C2): the banner says so and offers the zero
    assert "drain" in message and "smu1 is back." in message
    assert (
        screen.handle("banners.notSafeMessage.actionButton").property("text")
        == "All outputs to 0 V"
    )
    # nothing lost, only a zero that failed: the plain "Try again"
    both = (
        NotSafe("gate", "smu1:a", Problem("driver-said", {"detail": "failed"})),
        NotSafe("drain", "smu1:b", Problem("driver-said", {"detail": "failed"})),
    )
    screen.show(bench_fake.view(zero=ZeroView("failed", both)))
    message = screen.handle("banners.notSafeMessage").property("text")
    assert "gate" in message and "drain" in message and "is back" not in message
    assert (
        screen.handle("banners.notSafeMessage.actionButton").property("text")
        == "Try again"
    )


# --- F1: the frame never moves ---------------------------------------------------------------------


def frame(screen: BenchScreen) -> tuple:
    return (
        box(screen.handle("shell.nav")),
        box(screen.handle("header")),
        box(screen.handle("shell.statusLine")),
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
        ("popups.addSheet", lambda: screen.ctrl(Qt.Key.Key_I)),
        ("shell.settings", lambda: screen.ctrl(Qt.Key.Key_Comma)),
        ("shell.finder", lambda: screen.ctrl(Qt.Key.Key_F)),
    ):
        opener()
        screen.open_at(sheet)
        check(sheet)
        screen.key(Qt.Key.Key_Escape)
        app.wait_until(
            lambda sheet=sheet: not screen.handle(sheet).property("opened"), sheet
        )
    screen.shown.click(screen.each("warnButton")[0])
    screen.open_at("popups.warning")
    check("noLimitsDialog")
    screen.key(Qt.Key.Key_Escape)
    # not visible, not just not opened: a dialog gives the focus back to its opener when it has
    # finished closing, and that must come before the test moves the focus itself
    app.wait_until(
        lambda: not screen.handle("popups.warning").property("visible"), "closed"
    )
    screen.focus_on(screen.handle("grid"))
    screen.key(Qt.Key.Key_Menu)
    screen.open_at("popups.dialogs.menu")
    check("instrumentMenu")
    screen.key(Qt.Key.Key_Escape)
    assert app.warnings == []


def status(screen: BenchScreen) -> tuple[str, str]:
    item = screen.handle("header.status")
    return item.property("status"), item.property("text")


# --- MUST 2: a refusal in the add sheet is shown only there ---------------------------------------------


def test_a_refusal_in_the_add_sheet_shows_nowhere_else_and_nothing_stays_after_the_fix(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.add_view())
    screen.ctrl(Qt.Key.Key_I)
    screen.open_at("popups.addSheet")
    screen.live.refuse["add_instrument"] = Refused(Problem("exists", {"name": "smu1"}))
    screen.type_into(screen.visible("popups.addSheet.instrumentName"), "smu1")
    screen.key(Qt.Key.Key_Return)
    until(
        lambda: (
            screen.handle("popups.addSheet.instrumentName").property("errorText") != ""
        ),
        what="the refusal in the sheet",
    )
    screen.shown.settle()
    assert not screen.handle(
        "banners.messageBanner"
    ).shown()  # no banner behind the sheet
    assert screen.handle("body").property("visible")
    # The name is corrected and the add works: the sheet closes, nothing stale is left.
    del screen.live.refuse["add_instrument"]
    screen.type_into(screen.visible("popups.addSheet.instrumentName"), "smu7")
    screen.key(Qt.Key.Key_Return)
    until(
        lambda: not screen.handle("popups.addSheet").property("opened"),
        what="the sheet closing",
    )
    screen.shown.settle()
    assert not screen.handle("banners.messageBanner").shown()
    assert screen.shown.warnings == []


def test_a_banner_that_is_there_goes_away_when_an_add_works(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    screen.live.refuse["connect"] = Refused(Problem("not-found", {"name": "smu1"}))
    screen.bench.connectInstrument("smu1")
    until(lambda: screen.handle("banners.messageBanner").shown(), what="the banner")
    screen.ctrl(Qt.Key.Key_I)
    screen.open_at("popups.addSheet")
    screen.type_into(screen.visible("popups.addSheet.instrumentName"), "smu7")
    screen.key(Qt.Key.Key_Return)
    until(
        lambda: not screen.handle("banners.messageBanner").shown(),
        what="the banner to go",
    )


# --- MUST 3: the header never says "limits set" unless every bound role has them -----------------------------


def accepted(*names: str) -> Any:
    base = bench_fake.view()
    roles = tuple(
        replace(r, limits=bench_fake.NO_LIMITS, limits_state="none", accepted=True)
        if r.name in names
        else r
        for r in base.roles
    )
    return replace(base, roles=roles)


def test_the_header_says_limits_set_only_when_every_bound_role_has_limits(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, accepted())
    assert status(screen) == ("ok", "Ready · limits set")


def test_the_header_names_the_role_that_works_without_limits_in_the_warning_tone(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, accepted("gate"))
    assert status(screen) == (
        "warn",
        "Ready · gate without limits",
    )
    assert "limits set" not in status(screen)[1]


def test_the_header_names_every_accepted_role(bench_screen: Make) -> None:
    screen = ready(bench_screen, accepted("gate", "drain"))
    state, text = status(screen)
    assert state == "warn" and "limits set" not in text
    assert text == "Ready · no limits, accepted"
    # Three roles, two of them accepted: both are listed.
    third = replace(
        bench_fake.role("drain", "smu1:b"), name="source", accepted=True, limits=()
    )
    base = accepted("gate")
    screen.show(replace(base, roles=base.roles + (third,)))
    assert status(screen)[1].endswith("· gate, source without limits")


# --- MUST 4: a missing instrument says why, in the header too --------------------------------------------------


def test_a_missing_instrument_is_not_on_this_pc_in_the_header(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.missing_view())
    assert (
        status(screen)[1] == "Not ready · no instrument · gate: smu9 is not on this PC"
    )


def test_a_simulated_instrument_turned_off_says_so_in_the_header_and_the_card(
    bench_screen: Make,
) -> None:
    view = bench_fake.missing_view()
    gate = replace(view.roles[0], missing=("simulated-off", "smu1"))
    screen = ready(bench_screen, replace(view, roles=(gate, view.roles[1])))
    screen.show(
        replace(
            view,
            roles=(gate, view.roles[1]),
            waiting=(Problem("missing", {"role": "gate", "instrument": "smu1"}),),
        )
    )
    until(
        lambda: (
            status(screen)[1]
            == "Not ready · gate: smu1 is simulated, turned off in Settings"
        ),
        what="the header",
    )
    assert (
        screen.each("missingLine")[0].property("text")
        == "smu1 is simulated, turned off in Settings"
    )


# --- the warning opens only when the core accepted it ----------------------------------------------------------


def test_a_refused_warning_shows_its_reason_and_no_dialog(bench_screen: Make) -> None:
    screen = ready(bench_screen, bench_fake.warning_view())
    screen.live.refuse["warn"] = Refused(Problem("busy", {"name": "gate"}))
    screen.shown.click(screen.each("warnButton")[0])
    until(lambda: screen.handle("banners.messageBanner").shown(), what="the reason")
    screen.shown.settle()
    assert screen.handle("popups.warning").property("opened") is False
    assert "Wait for the channel" in screen.handle("banners.messageBanner").property(
        "text"
    )
    assert ("warn", "gate") in screen.live.calls
    assert screen.shown.warnings == []


# --- a closed channel box never binds on an arrow key ----------------------------------------------------------


def binds(screen: BenchScreen) -> list[tuple[Any, ...]]:
    return [c for c in screen.live.calls if c[0] == "bind"]


def test_arrows_on_the_closed_channel_box_open_the_list_and_bind_nothing(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    box = screen.field(screen.each("choice")[0])
    screen.focus_on(box)
    for key in (Qt.Key.Key_Down, Qt.Key.Key_Down, Qt.Key.Key_Down):
        screen.key(key)
    screen.shown.settle()
    assert binds(screen) == []
    # Up, Space, Enter and Alt+Down on a closed box open it too: none of them binds.
    for key, modifier in (
        (Qt.Key.Key_Escape, None),
        (Qt.Key.Key_Up, None),
        (Qt.Key.Key_Escape, None),
        (Qt.Key.Key_Space, None),
        (Qt.Key.Key_Escape, None),
        (Qt.Key.Key_Return, None),
        (Qt.Key.Key_Escape, None),
        (Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier),
    ):
        screen.key(key, modifier)
        screen.shown.settle()
    assert binds(screen) == [] and screen.bench.active
    assert box.property("visualFocus") is True or box.property("activeFocus") is True


def test_only_enter_on_an_item_of_the_open_list_binds(bench_screen: Make) -> None:
    screen = ready(bench_screen)
    box = screen.field(screen.each("choice")[0])
    screen.focus_on(box)
    screen.key(Qt.Key.Key_Down)  # opens
    screen.shown.settle()
    assert binds(screen) == []
    screen.key(Qt.Key.Key_Up)  # moves inside the open list (to "none"): still nothing
    screen.shown.settle()
    assert binds(screen) == []
    screen.key(Qt.Key.Key_Return)
    until(lambda: binds(screen) != [], what="the bind")
    assert len(binds(screen)) == 1 and binds(screen)[0][:2] == ("bind", "gate")


# --- the three limit labels never elide at the default window width --------------------------

LABELS = {
    "en": ["Maximum voltage", "Largest jump", "Wait between steps"],
    "it": ["Tensione massima", "Salto massimo", "Attesa tra i passi"],
}
LONG_FORM = {"en": "Delay between steps", "it": "Ritardo tra i passi"}


class Text(NamedTuple):
    """What a text item showed when it was looked at: plain data, no item."""

    text: str
    fits: bool
    measured: bool  # the item reports a `contentWidth`


def _texts(handle: Handle) -> list[Text]:
    """The visible text items below `handle`, as data: the wrappers live only inside this call."""
    return [
        Text(
            t.property("text"),
            fits(t)
            if t.property("implicitWidth") is not None
            and not t.property("wrap")  # a wrapped text is never cut
            else True,
            t.property("contentWidth") is not None,
        )
        for t in walk(handle.item(), "the texts of a card")
        if t.isVisible() and isinstance(t.property("text"), str)
    ]


@pytest.mark.parametrize("language", ["en", "it"])
def test_the_limit_labels_do_not_elide_and_the_long_form_stays_as_description(
    bench_screen: Make, language: str
) -> None:

    screen = ready(bench_screen)
    screen.handle("shell.nav.languageSwitch").activated.emit(language)
    until(
        lambda: screen.shown.bridges.language.snapshot["language"] == language,
        what="language",
    )
    screen.shown.settle()
    for role in ("gate", "drain"):
        fields = screen.limits(role)
        assert len(fields) == 3
        for field, words in zip(fields, LABELS[language], strict=True):
            labels = [t for t in _texts(field) if t.text == words]
            assert len(labels) == 1, (role, words)
            assert labels[0].fits, (role, words)
        delay = accessible(screen.field(fields[2]), "Description")
        assert LONG_FORM[language] in delay


# --- Esc stops the walk of the focused channel; the list of roles changing keeps typed text -----


def test_esc_during_a_walk_of_the_focused_channel_stops_it(bench_screen: Make) -> None:
    screen = ready(bench_screen, bench_fake.walking_view())
    gate = screen.card("gate")
    assert gate.property("title") == "gate"
    for kind in ("limitField", "setField", "setButton"):
        item = screen.limits("gate")[0] if kind == "limitField" else gate.part(kind)
        screen.focus_on(screen.field(item) if kind != "setButton" else item)
        before = len(screen.live.called("stop"))
        screen.key(Qt.Key.Key_Escape)
        until(
            lambda before=before: len(screen.live.called("stop")) == before + 1,
            what=f"stop from {kind}",
        )
        assert screen.live.called("stop")[-1] == ("gate",)
        assert screen.shown.bridges.shell.project != ""
    # a card that is not walking: Esc does not stop anything, it leaves the project as usual
    screen.focus_on(screen.field(screen.limits("drain")[0]))
    stops = len(screen.live.called("stop"))
    screen.to_overview()  # Esc stops nothing, and goes to the overview
    screen.key(Qt.Key.Key_Escape)
    until(
        lambda: screen.shown.bridges.shell.project == "" or screen.bench.closing,
        what="Esc leaves",
    )
    assert len(screen.live.called("stop")) == stops


def _texts_of(screen: BenchScreen, role: str) -> tuple[str, str]:
    card = screen.card(role)
    limit = screen.limits(role)[2]
    set_to = card.part("setField")
    return limit.property("text"), set_to.property("text")


def test_roles_appearing_disappearing_and_changing_order_keep_each_typed_text(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    base = screen.live.current
    gate, drain = base.roles
    source = bench_fake.role("source", None)

    def type_in(role: str, delay: str, value: str) -> None:
        screen.type_into(screen.limits(role)[2], delay)
        card = screen.card(role)
        field = card.part("setField")
        screen.type_into(field, value)

    type_in("drain", "0.5", "7")
    type_in("gate", "0.2", "3")
    screen.focus_on(screen.handle("instruments.grid"))
    assert _texts_of(screen, "drain") == ("0.5", "7")
    # a role appears, in front: the order changes
    screen.show(replace(base, roles=(source, gate, drain)))
    assert _texts_of(screen, "drain") == ("0.5", "7")
    assert _texts_of(screen, "gate") == ("0.2", "3")
    assert _texts_of(screen, "source")[1] == ""
    type_in("source", "0.3", "9")
    # the first one disappears and the rest change places
    screen.show(replace(base, roles=(drain, source)))
    screen.shown.settle()
    screen.shown.settle()  # the grid lays the cards out a frame after the model changes
    assert _texts_of(screen, "drain") == ("0.5", "7")
    assert _texts_of(screen, "source") == ("0.3", "9")
    screen.shown.settle()
    screen.shown.settle()
    assert [c.property("title") for c in screen.shown_in("roles.roleCards")] == [
        "drain",
        "source",
    ]
    screen.show(replace(base, roles=(source, drain, gate)))
    assert _texts_of(screen, "drain") == ("0.5", "7")
    assert _texts_of(screen, "source") == ("0.3", "9")
    assert _texts_of(screen, "gate")[1] == ""
    assert screen.shown.warnings == []


@pytest.mark.parametrize("language", ["en", "it"])
def test_the_readings_and_the_set_to_row_never_elide_at_the_default_width(
    bench_screen: Make, language: str
) -> None:
    screen = ready(bench_screen)
    screen.handle("shell.nav.languageSwitch").activated.emit(language)
    until(
        lambda: screen.shown.bridges.language.snapshot["language"] == language,
        what="language",
    )
    screen.shown.settle()
    for role in ("gate", "drain"):
        card = screen.card(role)
        screen.shown.wait_until(
            lambda: card.part("setField").exists(),
            f"the set field of {role} after the language change",
        )
        for shown in _texts(card):
            if shown.measured:
                assert shown.fits, (role, shown.text)
        placeholder = card.part("setField")
        assert placeholder.property("width") > 0


MIN_WIDTH = 960  # Theme.windowMinWidth


def language(screen: BenchScreen, code: str) -> None:
    screen.handle("shell.nav.languageSwitch").activated.emit(code)
    until(lambda: screen.shown.bridges.language.snapshot["language"] == code, what=code)
    screen.shown.settle()


# --- "Search for instruments" is not "Add instrument" ---------------------------------------


def test_search_for_instruments_searches_even_when_the_sheet_is_already_open(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    screen.ctrl(Qt.Key.Key_I)
    screen.open_at("popups.addSheet")
    until(lambda: searches(screen) == 1, what="the search of the opening")
    screen.handle("").invoke("searchInstruments")
    until(lambda: searches(screen) == 2, what="a fresh search")
    assert screen.handle("popups.addSheet").property("opened")
    assert screen.shown.warnings == []


def test_search_for_instruments_opens_the_sheet_and_searches_once(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    assert searches(screen) == 0
    screen.handle("").invoke("searchInstruments")
    screen.open_at("popups.addSheet")
    until(lambda: searches(screen) == 1, what="the search")
    screen.shown.settle()
    assert searches(screen) == 1


# --- the right side of the status line elides from its left ---------------------------------


def long_status_view() -> Any:
    """Two instruments with long names and a gate that works without limits: the longest right side."""
    base = bench_fake.accepted_view()
    first = replace(base.instruments[0], name="source-meter-one")
    second = replace(first, name="source-meter-two", channels=("two:a", "two:b"))
    return replace(base, instruments=(first, second))


class Label(NamedTuple):
    truncated: bool
    content: float
    width: float


class Entry(NamedTuple):
    """One entry of the status line, measured at one instant: plain data, no item."""

    left: float
    right: float
    width: float
    elide: Any
    natural: Any
    labels: list[Label]


class Strip(NamedTuple):
    width: float
    left: float  # on the scene
    right: float
    entries: list[Entry]


def entry_boxes(screen: BenchScreen) -> Strip:
    """The container of the entries and the entries shown in it, left to right."""
    box = screen.visible("shell.statusLine.entryBox").item()
    shown = []
    for child in box.childItems():
        child = checked(child, "an entry of the status line")
        if not (child.isVisible() and child.width() > 0):
            continue
        # the entry itself comes first in the walk: its labels are what is below it
        below = list(walk(child, "an entry of the status line"))[1:]
        labels = [
            Label(
                i.property("truncated") is True,
                i.property("contentWidth") or 0,
                i.width(),
            )
            for i in below
            if i.property("truncated") is not None
        ]
        shown.append(
            Entry(
                child.x(),
                child.x() + child.width(),
                child.width(),
                child.property("elide"),
                child.property("naturalWidth"),
                labels,
            )
        )
    return Strip(
        box.width(),
        box.mapToScene(box.boundingRect().topLeft()).x(),
        box.mapToScene(box.boundingRect().topRight()).x(),
        sorted(shown, key=lambda found: found.left),
    )


@pytest.mark.parametrize("code", ["en", "it"])
@pytest.mark.parametrize("width", [MIN_WIDTH, 1100, 1400])
def test_the_status_entries_elide_from_the_left_and_never_cut_a_glyph(
    bench_screen: Make, code: str, width: int
) -> None:
    screen = ready(bench_screen, long_status_view())
    language(screen, code)
    window = screen.shown.window
    window.resize(width, 700)
    screen.shown.wait_until(lambda: window.width() == width, "the width")
    screen.shown.settle()
    window.grabWindow()  # lays out what is waiting
    texts = [text for _status, text in screen.entries()]
    assert len(texts) == 3
    assert any("gate" in text for text in texts)
    strip = entry_boxes(screen)
    assert strip.entries, "something stays visible"
    assert strip.right <= screen.handle("shell.statusLine").property("width") + 1
    assert strip.left >= 0
    for (
        entry
    ) in strip.entries:  # whole entries inside the clipped box: no glyph is cut off
        assert entry.left >= -1 and entry.right <= strip.width + 1, (
            entry.left,
            entry.right,
            strip.width,
        )
        assert entry.labels
        if entry.labels[0].truncated:
            assert entry.width >= 90, "a cut entry shows a readable part"
        assert entry.elide == Qt.TextElideMode.ElideLeft.value
        for label in entry.labels:
            if label.truncated:
                assert label.content <= label.width + 2
    for before, after in zip(strip.entries, strip.entries[1:], strict=False):
        assert after.left >= before.right, "entries do not overlap"
    hints = screen.shown_in("shell.statusLine.hintViews")
    if hints and strip.entries:
        last = max(h.mapToScene(h.boundingRect().topRight()).x() for h in hints)
        assert strip.left >= last - 1, "the entries do not reach the keys"
    assert screen.shown.warnings == []


def test_at_the_narrowest_window_the_longest_right_side_is_cut_not_dropped(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, long_status_view())
    window = screen.shown.window
    window.resize(MIN_WIDTH, 700)
    screen.shown.wait_until(lambda: window.width() == MIN_WIDTH, "the width")
    screen.shown.settle()
    window.grabWindow()
    strip = entry_boxes(screen)
    last = strip.entries[
        -1
    ]  # the rightmost entry shows whole: its text is the gate's or an instrument's
    assert abs(last.right - strip.width) <= 1
    assert last.labels and not any(label.truncated for label in last.labels)
    wide = window.width() * 2
    window.resize(wide, 700)
    screen.shown.wait_until(lambda: window.width() == wide, "the width")
    screen.shown.settle()
    window.grabWindow()
    assert len(entry_boxes(screen).entries) == 3  # there is room, all show


# --- the elapsed-time timer ---------------------------------------------------------------------


def test_the_preparing_timer_runs_only_while_preparing_and_the_screen_is_shown(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.preparing_view())
    timer = screen.handle("preparingTimer")
    bench = screen.handle("")
    assert timer.property("running") is True
    bench.setProperty("visible", False)  # the user is somewhere else
    screen.shown.settle()
    assert timer.property("running") is False
    bench.setProperty("visible", True)
    screen.shown.settle()
    assert timer.property("running") is True
    screen.show(bench_fake.view())  # nothing is preparing
    assert timer.property("running") is False
    assert screen.shown.warnings == []


def test_the_screen_hidden_stops_the_timer_even_if_something_is_preparing(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.preparing_view())
    bench = screen.handle("")
    bench.setProperty("visible", False)
    screen.shown.settle()
    timer = screen.handle("preparingTimer")
    assert screen.handle("").property("preparing") is True
    assert timer.property("running") is False


def test_an_entry_that_only_partly_fits_is_cut_with_an_ellipsis_not_dropped(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, long_status_view())
    window = screen.shown.window
    window.resize(1100, 700)
    screen.shown.wait_until(lambda: window.width() == 1100, "the width")
    screen.shown.settle()
    window.grabWindow()
    first = entry_boxes(screen).entries
    assert len(first) == 3
    labels = first[0].labels
    assert labels[0].truncated is True
    assert first[0].width < first[0].natural
