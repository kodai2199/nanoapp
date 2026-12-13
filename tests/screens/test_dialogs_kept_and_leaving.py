"""Review fixes of M6.4 steps 7-8, batch B: Before this run, the leaving sheet, kept words, the queue
row's summary. A summary the plugin leaves empty is a ready one; a dialog never pushes its buttons off
the window; the sheet lists the channels of a list role; kept channels are named as the bench names
them; the refusal "kept" is a list; "Show more" is a button; plugin lines are plain text."""

from __future__ import annotations

import threading
from dataclasses import replace
from typing import Any

import pytest
from nanoapp.bridges.base import said
from nanoapp_core.errors import Refused
from nanoapp_core.formcheck import ConfirmResult
from nanoapp_core.live.views import KeptChannel
from PySide6.QtCore import Qt
from PySide6.QtQml import QQmlEngine, QQmlExpression

from tools.fakes import bench as bench_fake
from tools.fakes import run as run_fake
from tests.harness.bench import Make as BenchMake
from tests.harness.bench import ready
from tests.bridges_support import until
from tests.harness.page import open_run
from tests.harness.experiments import Make
from tests.run_support import RunSet
from tests.bridges.test_bridges_run_confirm import asked
from tests.bridges.test_bridges_run_confirm import ready as lockin_ready
from tests.screens.test_experiment_page_confirm import (
    closed,
    ctrl_enter,
    is_open,
    pulses,
    starts,
)
from tests.screens.test_kept_result import detail, tell_kept
from tests.screens.test_leaving_screen import (
    going,
    shown_sheet,
    stopping,
    way_escape,
)
from tests.screens.test_queue_summary import FIRST, more, queue_page, shown
from nanoapp_sdk.problem import Problem

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
    "tests.run_support",
)


def inside(screen: Any, name: str) -> bool:
    """The item is whole inside the window."""
    item = screen.one(name).item()
    top = item.mapToItem(None, 0, 0)
    window = screen.shown.window
    return (
        top.x() >= 0
        and top.y() >= 0
        and top.x() + item.width() <= window.width()
        and top.y() + item.height() <= window.height()
    )


def plain(handle: Any) -> bool:
    """The label shows its text as it is, never as rich text."""
    item = handle.item()
    expression = QQmlExpression(
        QQmlEngine.contextForObject(item), item, "textFormat === Text.PlainText"
    )
    return expression.evaluate()[0] is True


# --- B1: a ready, empty summary -------------------------------------------------------------------


def test_the_bridge_says_when_the_summary_is_in(run_set: RunSet) -> None:
    control = lockin_ready(run_set)
    seen: list[int] = []
    run_set.run.confirmReadyChanged.connect(lambda: seen.append(1))
    assert run_set.run.confirmReady is False
    control.confirm_gate = threading.Event()
    try:
        run_set.run.start()
        until(lambda: run_set.run.confirming, what="the question")
        assert run_set.run.confirmReady is False
    finally:
        control.confirm_gate.set()
    until(lambda: run_set.run.confirmReady, what="the summary in")
    assert seen
    run_set.run.cancelConfirm()
    assert run_set.run.confirmReady is False


def test_an_empty_summary_is_a_ready_one(run_set: RunSet) -> None:
    control = lockin_ready(run_set)
    control.confirm_hook = lambda request: ConfirmResult((), request=request)
    asked(run_set, control)
    until(lambda: run_set.run.confirmReady, what="ready")
    assert run_set.run.confirming and run_set.run.confirmation == []
    run_set.run.confirmStart()
    until(lambda: control.called("start"), what="the start")


def test_an_empty_summary_does_not_keep_the_dialog_busy(
    experiments_screen: Make,
) -> None:
    page = pulses(experiments_screen)
    control = page.screen.seams.controls[-1]
    control.confirm = lambda request: ConfirmResult((), request=request)
    page.screen.click(page.screen.one("startButton"))
    shown_ = page.screen.shown
    shown_.wait_until(lambda: is_open(page), "the dialog open")
    shown_.wait_until(lambda: page.run.confirmReady, "ready")
    shown_.settle()
    assert page.screen.items("confirmBusy") == []
    assert page.screen.one("confirmStart").property("busy") is False
    assert page.screen.texts("confirmLine") == []
    assert page.screen.texts("confirmNone") == ["Nothing to confirm"]
    ctrl_enter(page)
    until(lambda: starts(page) == 1, what="the start")
    closed(page)


# --- B2: a long dialog scrolls its body, its buttons stay ----------------------------------------


def test_forty_lines_scroll_and_the_buttons_stay_in_the_window(
    experiments_screen: Make,
) -> None:
    page = pulses(experiments_screen)
    lines = tuple(f"Line {i} of the summary" for i in range(40))
    control = page.screen.seams.controls[-1]
    control.confirm = lambda request: ConfirmResult(lines, request=request)
    page.screen.click(page.screen.one("startButton"))
    shown_ = page.screen.shown
    shown_.wait_until(lambda: is_open(page), "the dialog open")
    shown_.wait_until(lambda: len(page.screen.items("confirmLine")) == 40, "lines")
    shown_.settle()
    body = page.screen.one("dialogBody").item()
    window = page.screen.shown.window
    assert body.height() <= window.height() * 0.6 + 1
    assert body.property("contentHeight") > body.height()  # it scrolls
    assert inside(page.screen, "confirmCancel") and inside(page.screen, "confirmStart")
    page.screen.key(Qt.Key.Key_Tab)  # Cancel -> Start: the buttons stay reachable
    assert page.screen.focus_name() == "confirmStart"
    page.screen.key(Qt.Key.Key_Escape)
    closed(page)


def test_twenty_four_kept_channels_do_not_push_leave_off_the_window(
    experiments_screen: Make,
) -> None:
    screen = going(experiments_screen, "leaving-kept")
    live = screen.fake.live
    live.kept_channels = [
        KeptChannel("smu1", f"c{i}", 0.5, "V", "r1", f"sources[{i}]") for i in range(24)
    ]
    live.fire("roles")
    until(lambda: len(screen.shown.bridges.bench.kept) == 24, what="24 kept")
    way_escape(screen)
    shown_sheet(screen)
    screen.shown.settle()
    assert len(screen.items("leavingKeptRow")) == 24
    body = screen.one("dialogBody").item()
    assert body.height() <= screen.shown.window.height() * 0.6 + 1
    assert inside(screen, "leavingStay") and inside(screen, "leavingConfirm")


# --- B3: the leaving sheet lists the channels of a list role --------------------------------------


@pytest.fixture
def lists_running(monkeypatch: pytest.MonkeyPatch) -> str:
    def scene() -> run_fake.Scene:
        going_ = run_fake._going(
            "running", view={"experiment": run_fake.LOCKIN, "title": "Lock-in sweep"}
        )
        return replace(
            going_,
            offers=(run_fake.lockin_offer(), run_fake.resistance_offer()),
            opened=run_fake.LOCKIN,
            specs={run_fake.LOCKIN: run_fake.lockin_spec()},
            layout=run_fake.lockin_layout(),
            bench="lists",
        )

    monkeypatch.setitem(run_fake.STATES, "lists-running", scene)
    return "lists-running"


def test_the_stopping_sheet_lists_the_channels_of_a_list_role(
    experiments_screen: Make, lists_running: str
) -> None:
    screen, _ = stopping(experiments_screen, lists_running)
    bridges = screen.shown.bridges
    used = set(bridges.run.usedRoles)
    want = [
        r
        for r in bridges.bench.roles
        if (r["role"] in used or r["name"] in used) and r["channel"] != ""
    ]
    assert {r["name"] for r in want} >= {"sources[0]", "sources[1]"}
    assert len(screen.items("leavingRow")) == len(want)
    readings = [str(h.property("text")) for h in screen.items("leavingReading")]
    assert "0.500 V" in readings  # the kept source's reading


# --- B4: the idle title of a map ------------------------------------------------------------------


def test_an_idle_map_plot_has_the_title_it_has_when_it_runs(
    experiments_screen: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    def scene() -> run_fake.Scene:
        offer = run_fake.lockin_map_offer()
        return run_fake.Scene(
            (replace(offer, plots=offer.plots[:1]), run_fake.resistance_offer()),
            opened=run_fake.LOCKIN,
            specs={run_fake.LOCKIN: run_fake.lockin_spec()},
            layout=run_fake.lockin_layout(),
            bench="lockin-form",
        )

    monkeypatch.setitem(run_fake.STATES, "map-idle", scene)
    page = open_run(experiments_screen, "map-idle")
    assert page.screen.one("idleTitle").property("text") == "R against Gate and bias"


# --- B5: kept words name the role as the bench does -----------------------------------------------


@pytest.fixture
def kept_on_lists(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setitem(
        run_fake.STATES,
        "done-kept-lists",
        lambda: replace(run_fake.STATES["done-kept"](), bench="lists"),
    )
    return "done-kept-lists"


def test_the_result_line_names_a_kept_role_by_its_label(
    experiments_screen: Make, kept_on_lists: str
) -> None:
    page = open_run(experiments_screen, kept_on_lists)
    tell_kept(
        page,
        (
            ("lockin", "lockin1:ref", 1.0, "V"),
            ("sources[1]", "lockin1:aux2", 0.5, "V"),
            ("sources[5]", "lockin1:aux9", None, "V"),
        ),
    )
    assert (
        "Lock-in kept on at 1.000 V, Sources 2 kept on at 0.500 V, Sources 6 kept on"
        in detail(page)
    )


# --- B6: the refusal "kept" is a list -------------------------------------------------------------


def test_a_kept_refusal_is_worded_from_its_parts(bench_screen: BenchMake) -> None:
    screen = ready(bench_screen, bench_fake.lists_view())
    screen.live.refuse["remove_channel"] = Refused(
        Problem(
            "kept",
            {
                "role": "sources[0]",
                "channel": "lockin1:aux1",
                "value": 0.5,
                "unit": "V",
            },
        )
    )
    seen: list[Any] = []
    screen.bench.refusedProblem.connect(
        lambda action, problem: seen.append((problem["code"], problem["facts"]))
    )
    screen.shown.click(screen.items("removeChannel")[0])
    until(lambda: screen.items("benchMessage") != [], what="the reason")
    assert seen == [
        (
            "kept",
            {
                "role": "sources[0]",
                "channel": "lockin1:aux1",
                "value": 0.5,
                "unit": "V",
            },
        )
    ]
    assert (
        screen.one("benchMessage").property("text")
        == "Sources 1 is kept on at 0.500 V: zero it on the bench first."
    )


def test_a_kept_refusal_with_no_value_is_worded_without_one(
    bench_screen: BenchMake,
) -> None:
    screen = ready(bench_screen, bench_fake.lists_view())
    screen.bench.refusedProblem.emit(
        "removeChannel",
        said(
            Problem(
                "kept", {"role": "sources[0]", "channel": "lockin1:aux1", "unit": "V"}
            )
        ),
    )
    until(
        lambda: (
            screen.items("benchMessage") != []
            and screen.one("benchMessage").property("text")
            == "Sources 1 is kept on: zero it on the bench first."
        ),
        what="the words",
    )


# --- B7: "Show more" is a button ------------------------------------------------------------------


def test_show_more_is_a_button_with_a_name_and_keys(experiments_screen: Make) -> None:
    page = queue_page(experiments_screen)
    screen = page.screen
    button = more(page, 1)
    assert button.item().property("focusPolicy") == Qt.FocusPolicy.StrongFocus
    from tests.harness.screen import accessible

    assert accessible(button, "Name") == "Show more"
    screen.focus_on(button.item())
    screen.key(Qt.Key.Key_Space)
    until(lambda: shown(page, 1) == FIRST, what="all lines by Space")
    assert accessible(more(page, 1), "Name") == "Show less"
    screen.focus_on(more(page, 1).item())
    screen.key(Qt.Key.Key_Return)
    until(lambda: shown(page, 1) == FIRST[:1], what="folded by Enter")


def test_show_more_is_reached_by_tab_from_its_row(experiments_screen: Make) -> None:
    from tests.screens.test_experiment_page_queue import focus_row

    page = queue_page(experiments_screen)
    focus_row(page, 1)
    for _ in range(6):
        if page.screen.focus_name() == "summaryMore":
            break
        page.screen.key(Qt.Key.Key_Tab)
    assert page.screen.focus_name() == "summaryMore"


# --- B8: plugin lines are plain text --------------------------------------------------------------


def test_the_summary_lines_of_a_queue_row_are_plain_text(
    experiments_screen: Make,
) -> None:
    page = queue_page(experiments_screen)
    page.screen.click(more(page, 1))
    until(lambda: shown(page, 1) == FIRST, what="all lines")
    lines = page.screen.items("summaryLine")
    assert lines
    assert all(plain(h) for h in lines)


def test_the_lines_of_the_dialog_are_plain_text(experiments_screen: Make) -> None:
    page = pulses(experiments_screen)
    lines = ("Vg <5 V> then <b>", "second")
    control = page.screen.seams.controls[-1]
    control.confirm = lambda request: ConfirmResult(lines, request=request)
    page.screen.click(page.screen.one("startButton"))
    # the lines are read top to bottom: wait for the layout to place them, not only to make them
    page.screen.shown.wait_until(
        lambda: page.screen.texts("confirmLine") == list(lines), "the lines in order"
    )
    assert all(plain(h) for h in page.screen.items("confirmLine"))


# --- B10: a plot title of no names ----------------------------------------------------------------


def test_a_plot_title_of_an_empty_list_is_empty(load_qml: Any) -> None:
    words = load_qml(
        "import QtQuick\nimport NanoApp.Screens\n"
        'QtObject { property string empty: RunWords.plotTitle([], "x")\n'
        'property string one: RunWords.plotTitle("Ids", "Vg")\n'
        'property string two: RunWords.plotTitle(["Ids", "Ig"], "Vg") }'
    )
    assert words.property("empty") == ""
    assert words.property("one") == "Ids against Vg"
    assert words.property("two") == "Ids, Ig against Vg"
