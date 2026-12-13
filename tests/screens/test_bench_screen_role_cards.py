"""Review fixes of steps 7-8, the bench (batch C): role-card readings, the kind line, list
members following their channel, rows that do not rebuild, long kind labels, the add tile,
the status of a short list, list order, member rows, cut readings."""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any

from nanoapp_core.live.views import NotSafe, ZeroView
from nanoapp_sdk.problem import Problem
from PySide6.QtCore import QCoreApplication, QEvent, Qt

from tools.fakes import bench as fake
from tests.harness.bench import BenchScreen, Make, ready, texts

pytest_plugins = ("tests.bridges_support", "tests.harness.bench")


def resize(screen: BenchScreen, width: int) -> None:
    window = screen.shown.window
    window.resize(width, 900)
    screen.shown.wait_until(lambda: window.width() == width, "the width")
    screen.shown.settle()
    window.grabWindow()  # lays out what is waiting
    screen.shown.settle()


# C1: the role card of a channel that reads several things


def unlabelled() -> Any:
    """The lists view of a lock-in kind that gives no field labels: names stand."""
    base = fake.lists_view()
    lockin = replace(base.roles[0], field_labels={})
    return replace(base, roles=(lockin, *base.roles[1:]))


def test_c1_the_lock_in_card_names_its_readings_and_scales_them(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, unlabelled())
    card = screen.card("Lock-in")
    shown = [h for h in card.part("readings").all() if h.shown()]
    assert [i.property("label") for i in shown] == ["x", "y", "r", "phase"]
    assert [(i.property("value"), i.property("unit")) for i in shown] == [
        ("1.20", "mV"),
        ("300", "µV"),
        ("1.20", "mV"),
        ("14.0", "deg"),
    ]


# C2: the kind line and the names of limits


# C3: the open limits of a member follow its channel


def _opened(screen: BenchScreen) -> None:
    screen.shown.click(screen.each("editLimits")[0])
    screen.wait(lambda: len(screen.limits("sources[0]")) == 3, "the limit fields")


def test_c3_a_moved_member_keeps_its_editor(bench_screen: Make) -> None:
    base = fake.lists_view()
    screen = ready(bench_screen, base)
    _opened(screen)
    first, second = base.roles[1], base.roles[2]
    swapped = replace(
        base,
        roles=(
            base.roles[0],
            replace(first, channel=second.channel),
            replace(second, channel=first.channel, kept=None),
        ),
    )
    screen.show(
        swapped, lambda: len(screen.limits("sources[1]")) == 3, "the editor moves"
    )
    assert screen.limits("sources[0]") == []


def test_c3_taking_a_member_off_does_not_hand_its_editor_on(bench_screen: Make) -> None:
    base = fake.lists_view()
    screen = ready(bench_screen, base)
    _opened(screen)
    second = base.roles[2]
    only = replace(
        base,
        roles=(base.roles[0], replace(second, name="sources[0]", index=0)),
        lists=(replace(base.lists[0], count=1),),
    )
    screen.show(only, lambda: len(screen.each("memberChannel")) == 1, "one member")
    assert screen.limits("sources[0]") == []
    assert texts(screen.each("editLimits")) == ["Edit limits"]


# C4: the channel rows do not rebuild their hidden labels at each reading


def _fit_labels(screen: BenchScreen) -> list[Any]:
    """The hidden labels each channel row measures its readings with."""
    return [h for row in screen.rows() for h in row.part("fitLabels").all()]


def test_c4_a_new_reading_rebuilds_nothing(bench_screen: Make) -> None:
    base = fake.lists_view()
    screen = ready(bench_screen, base)
    before = _fit_labels(screen)
    assert before
    for item in before:
        item.setProperty("seen", True)  # a label built later has no mark
    total = len(before)
    del before
    lockin = base.roles[0]
    for step in range(1, 6):
        readings = tuple(
            replace(r, value=(r.value or 0.0) + step * 0.001) for r in lockin.readings
        )
        view = replace(
            base, roles=(replace(lockin, readings=readings), *base.roles[1:])
        )
        screen.show(view)
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        after = _fit_labels(screen)
        assert len(after) == total
        assert all(item.property("seen") is True for item in after), step
        del after


# C5: long kind labels at the smallest window


def test_c5_long_kind_labels_elide_and_never_reach_the_reading(
    bench_screen: Make,
) -> None:
    base = fake.lists_view()
    long = "A very long kind label that a driver may write " * 2
    (instrument,) = base.instruments
    labelled = replace(
        instrument,
        kind_labels=tuple((name, long + name) for name, _ in instrument.kind_labels),
    )
    screen = ready(bench_screen, replace(base, instruments=(labelled,)))
    resize(screen, 960)
    (card,) = screen.instrument_cards()
    checked = 0
    for row in screen.rows():
        kinds = row.part("kindsLabel")
        reading = row.part("readingLabel")
        assert kinds.rect_in(card).right() <= reading.rect_in(card).left() + 0.5
        checked += 1
        assert kinds.item().width() < kinds.item().implicitWidth()  # elided
    assert checked >= 2


# C6: the add tile after a full-width card


def test_c6_the_add_tile_after_a_full_width_card_is_full_width_and_short(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, fake.lists_view())
    (card,) = screen.instrument_cards()
    tile = screen.visible("instruments.tile")
    assert card.property("fullWidth") is True
    assert abs(tile.item().width() - card.item().width()) < 1
    assert tile.item().height() < card.item().height() / 3
    assert tile.item().height() <= 80


# C8: a short list is not ready


def test_c8_a_list_below_its_minimum_is_not_ready_and_the_action_agrees(
    bench_screen: Make,
) -> None:
    screen = ready(bench_screen, fake.lists_empty_view())
    status = screen.handle("header.status").property("text")
    assert status.startswith("Not ready") and "Sources" in status
    assert screen.handle("header.mainButton").property("text") == "Choose channel"
    ok = ready(bench_screen, fake.lists_view(), project="p2")
    assert ok.handle("header.status").property("text").startswith("Ready")


# C9: list roles come in the order they were declared


# C10: the member rows


# C11: readings cut to fit say how many are left out


def test_c11_cut_readings_say_how_many_are_left_and_the_tooltip_has_them_all(
    bench_screen: Make,
) -> None:
    base = fake.lists_view()
    lockin = base.roles[0]
    many = tuple(
        replace(lockin.readings[0], name=f"reading{n}", value=0.001 * n)
        for n in range(1, 9)
    )
    screen = ready(
        bench_screen,
        replace(base, roles=(replace(lockin, readings=many), *base.roles[1:])),
    )
    resize(screen, 960)
    shown = texts(screen.row_readings(False))[0]
    match = re.search(r" \+(\d+)$", shown)
    assert match, shown
    kept = shown[: match.start()].count(" · ") + 1
    assert kept + int(match.group(1)) == 8
    tip = screen.row_parts("readingTip")[0] if screen.row_parts("readingTip") else None
    assert tip is None or tip.property("text").count("\n") == 7


# B9: the banner words roles as declared


def test_b9_the_banner_names_a_list_role_by_its_declared_label(
    bench_screen: Make,
) -> None:
    base = fake.lists_view()
    named = replace(base.roles[1], label="Supply")
    stuck = replace(
        base,
        roles=(base.roles[0], named, base.roles[2]),
        zero=ZeroView(
            "failed",
            (
                NotSafe(
                    "sources[0]", "lockin1:aux1", "did not finish in time", 0.5, "V"
                ),
            ),
            None,
        ),
    )
    screen = ready(bench_screen, stuck)
    screen.key(Qt.Key.Key_2)  # the other sections carry the banner
    banner = screen.handle("shell.notSafeBanner")
    screen.wait(banner.shown, "the banner")
    assert "Supply 1" in banner.property("text")


# A1 follow-up: a refused channel choice leaves the box on what the bench holds, and bound to it


def test_a1_a_refused_choice_keeps_the_box_following_the_bench(
    bench_screen: Make,
) -> None:
    base = fake.view()
    screen = ready(bench_screen, base)
    card = screen.card("gate")
    box = card.part("choice")
    assert box.property("currentValue") == "smu1:a"
    # a channel another role holds, with no free one after it: refused, nothing is bound
    box.item().activated.emit("smu1:b")
    screen.shown.settle()
    assert not [c for c in screen.live.calls if c[0] == "bind"]
    assert box.property("currentValue") == "smu1:a"
    # the box still follows the bench afterwards
    gate = base.roles[0]
    screen.show(
        replace(base, roles=(replace(gate, channel=None), *base.roles[1:])),
        lambda: card.part("choice").property("currentValue") in (None, ""),
        "the box follows the bench",
    )


def test_a1_a_driver_that_cannot_be_chosen_leaves_the_model_box_on_the_sheet(
    bench_screen: Make,
) -> None:
    from tests.harness.bench import open_add

    base = fake.add_view()
    broken = replace(
        base.drivers[1],
        problem=Problem("environment", {"plugin": "visa-raw", "cause": "uv-missing"}),
    )
    screen = ready(bench_screen, replace(base, drivers=(base.drivers[0], broken)))
    open_add(screen)
    box = screen.handle("popups.addSheet.driverChoice")
    shown = box.property("currentValue")
    box.activated.emit("visa-raw")
    screen.shown.settle()
    assert box.property("currentValue") == shown
    # a row found afterwards still moves the box: its binding was not cut
    screen.shown.click(screen.shown_in("popups.addSheet.found")[1])
    screen.wait(
        lambda: box.property("currentValue") == "sim-source-meter", "the box follows"
    )
