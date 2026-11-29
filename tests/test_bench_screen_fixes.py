"""What the review of the bench screen found (M5 step 7, fixes): refusals shown once, the header's truth,
the words of a missing instrument, the warning only when allowed."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest

from nanoapp import bench_fake
from nanoapp_core.live import BenchRefused, Reason
from PySide6.QtCore import Qt

from tests.bench_screen_support import Screen
from tests.bridges_support import until

pytest_plugins = ("tests.bridges_support", "tests.bench_screen_support")

Make = Callable[..., Screen]


def ready(make: Make, view: Any = None, **kwargs: Any) -> Screen:
    screen = make(view if view is not None else bench_fake.view(), **kwargs)
    until(lambda: screen.bench.active, what="the bench")
    screen.shown.settle()
    return screen


def status(screen: Screen) -> tuple[str, str]:
    item = screen.one("benchStatus")
    return item.property("status"), item.property("text")


# --- MUST 2: a refusal in the add sheet is shown only there ---------------------------------------------


def test_a_refusal_in_the_add_sheet_shows_nowhere_else_and_nothing_stays_after_the_fix(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, bench_fake.add_view())
    screen.ctrl(Qt.Key.Key_I)
    screen.open_sheet("addInstrumentSheet")
    screen.live.refuse["add_instrument"] = BenchRefused("exists", "smu1")
    screen.type_into(screen.one("instrumentName"), "smu1")
    screen.key(Qt.Key.Key_Return)
    until(
        lambda: screen.shown.find("instrumentName").property("errorText") != "",
        what="the refusal in the sheet",
    )
    screen.shown.settle()
    assert screen.items("benchMessage") == []  # no banner behind the sheet
    assert screen.prop("benchBody", "visible")
    # The name is corrected and the add works: the sheet closes, nothing stale is left.
    del screen.live.refuse["add_instrument"]
    screen.type_into(screen.one("instrumentName"), "smu7")
    screen.key(Qt.Key.Key_Return)
    until(
        lambda: not screen.shown.find("addInstrumentSheet").property("opened"),
        what="the sheet closing",
    )
    screen.shown.settle()
    assert screen.items("benchMessage") == []
    assert screen.shown.warnings == []


def test_a_banner_that_is_there_goes_away_when_an_add_works(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    screen.live.refuse["connect"] = BenchRefused("not-found", "smu1")
    screen.bench.connectInstrument("smu1")
    until(lambda: screen.items("benchMessage") != [], what="the banner")
    screen.ctrl(Qt.Key.Key_I)
    screen.open_sheet("addInstrumentSheet")
    screen.type_into(screen.one("instrumentName"), "smu7")
    screen.key(Qt.Key.Key_Return)
    until(lambda: screen.items("benchMessage") == [], what="the banner to go")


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
    assert status(screen) == ("ok", "Ready · gate smu1·a, drain smu1·b · limits set")


def test_the_header_names_the_role_that_works_without_limits_in_the_warning_tone(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, accepted("gate"))
    assert status(screen) == (
        "warn",
        "Ready · gate smu1·a, drain smu1·b · gate without limits",
    )
    assert "limits set" not in status(screen)[1]


def test_the_header_names_every_accepted_role(bench_screen: Make) -> None:
    screen = ready(bench_screen, accepted("gate", "drain"))
    state, text = status(screen)
    assert state == "warn" and "limits set" not in text
    assert text == "Ready · gate smu1·a, drain smu1·b · no limits, accepted"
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
    assert status(screen)[1] == "Not ready · gate: smu9 is not on this PC"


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
            waiting=(Reason("missing", "gate", "smu1"),),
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
        screen.prop("missingLine", "text")
        == "smu1 is simulated, turned off in Settings"
    )


# --- the warning opens only when the core accepted it ----------------------------------------------------------


def test_a_refused_warning_shows_its_reason_and_no_dialog(bench_screen: Make) -> None:
    screen = ready(bench_screen, bench_fake.warning_view())
    screen.live.refuse["warn"] = BenchRefused("busy", "gate")
    screen.shown.click(screen.items("warnButton")[0])
    until(lambda: screen.items("benchMessage") != [], what="the reason")
    screen.shown.settle()
    assert screen.shown.find("noLimitsDialog").property("opened") is False
    assert "Wait for the channel" in screen.prop("benchMessage", "text")
    assert ("warn", "gate") in screen.live.calls
    assert screen.shown.warnings == []


# --- a closed channel box never binds on an arrow key ----------------------------------------------------------


def binds(screen: Screen) -> list[tuple[Any, ...]]:
    return [c for c in screen.live.calls if c[0] == "bind"]


def test_arrows_on_the_closed_channel_box_open_the_list_and_bind_nothing(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen)
    box = screen.field(screen.items("channelChoice")[0])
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
    box = screen.field(screen.items("channelChoice")[0])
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
    "en": ["Maximum voltage", "Largest step", "Step delay"],
    "it": ["Tensione massima", "Passo massimo", "Ritardo tra passi"],
}
LONG_FORM = {"en": "Delay between steps", "it": "Ritardo tra i passi"}


def _texts(item: Any) -> list[Any]:
    found, stack = [], [item]
    while stack:
        current = stack.pop()
        if not hasattr(current, "childItems"):
            continue
        stack.extend(current.childItems())
        if current.isVisible() and isinstance(current.property("text"), str):
            found.append(current)
    return found


@pytest.mark.parametrize("language", ["en", "it"])
def test_the_limit_labels_do_not_elide_and_the_long_form_stays_as_description(
    bench_screen: Make, language: str
) -> None:
    from tests.test_bench_screen import accessible

    screen = ready(bench_screen)
    screen.shown.find("languageSwitch").activated.emit(language)
    until(lambda: screen.shown.bridges.language.language == language, what="language")
    screen.shown.settle()
    for role in ("gate", "drain"):
        fields = screen.limits(role)
        assert len(fields) == 3
        for field, words in zip(fields, LABELS[language], strict=True):
            labels = [t for t in _texts(field) if t.property("text") == words]
            assert len(labels) == 1, (role, words)
            label = labels[0]
            assert label.property("truncated") is not True, (role, words)
            assert label.property("contentWidth") <= label.width() + 1, (role, words)
        delay = accessible(screen.field(fields[2]), "Description")
        assert LONG_FORM[language] in delay


# --- Esc stops the walk of the focused channel; the list of roles changing keeps typed text -----


def test_esc_during_a_walk_of_the_focused_channel_stops_it(bench_screen: Make) -> None:
    screen = ready(bench_screen, bench_fake.walking_view())
    gate = screen.card("gate")
    assert gate.property("title") == "gate"
    for kind in ("limitField", "setField", "setButton"):
        item = next(c for c in screen.items(kind) if gate.isAncestorOf(c))
        screen.focus_on(screen.field(item) if kind != "setButton" else item)
        before = len(screen.live.called("stop"))
        screen.key(Qt.Key.Key_Escape)
        until(
            lambda before=before: len(screen.live.called("stop")) == before + 1,
            what=f"stop from {kind}",
        )
        assert screen.live.called("stop")[-1] == ("gate",)
        assert screen.shown.bridges.shell.group != ""
    # a card that is not walking: Esc does not stop anything, it leaves the group as usual
    drain = screen.card("drain")
    field = next(c for c in screen.items("limitField") if drain.isAncestorOf(c))
    screen.focus_on(screen.field(field))
    stops = len(screen.live.called("stop"))
    screen.key(Qt.Key.Key_Escape)
    until(
        lambda: screen.shown.bridges.shell.group == "" or screen.bench.closing,
        what="Esc leaves",
    )
    assert len(screen.live.called("stop")) == stops


def _texts_of(screen: Screen, role: str) -> tuple[str, str]:
    card = screen.card(role)
    limit = next(c for c in screen.limits(role)[2:3] if card.isAncestorOf(c))
    set_to = next(c for c in screen.items("setField") if card.isAncestorOf(c))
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
        field = next(c for c in screen.items("setField") if card.isAncestorOf(c))
        screen.type_into(field, value)

    type_in("drain", "0.5", "7")
    type_in("gate", "0.2", "3")
    screen.focus_on(screen.shown.find("instrumentGrid"))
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
    assert [c.property("title") for c in screen.items("channelCard")] == [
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
    screen.shown.find("languageSwitch").activated.emit(language)
    until(lambda: screen.shown.bridges.language.language == language, what="language")
    screen.shown.settle()
    for role in ("gate", "drain"):
        card = screen.card(role)
        for item in _texts(card):
            if item.property("contentWidth") is None:
                continue
            assert item.property("truncated") is not True, (role, item.property("text"))
            assert item.property("contentWidth") <= item.width() + 1, (
                role,
                item.property("text"),
            )
        placeholder = next(c for c in screen.items("setField") if card.isAncestorOf(c))
        assert placeholder.property("width") > 0
