"""Another experiment's page while a run goes: a form that cannot run says why and is not queued (the
form's own reason comes before "a run is going"), one "Add to queue" only, and once the form waits in the
queue the line says so. The fake core says `run-active` first among the other experiment's blockers, as
the real one does."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt

from nanoapp.bridges.base import said
from nanoapp_sdk.problem import Problem

from tools.fakes import run as run_fake
from tests.bridges_support import until
from tests.harness.page import open_run, PageScreen, ready_other
from tests.harness.experiments import Make
from tests.screens.test_experiment_page_belongs import other_page
from tests.screens.test_experiment_page_queue import CTRL_SHIFT, core_says, queue_calls

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)

CTRL = Qt.KeyboardModifier.ControlModifier


def other_while_running(make: Make, ready: bool) -> PageScreen:
    page = open_run(make, "running")
    if ready:
        ready_other(page)
    other = other_page(page)
    other.screen.shown.settle()
    return other


def test_a_form_that_cannot_run_says_why_and_is_not_queued(
    experiments_screen: Make,
) -> None:
    other = other_while_running(experiments_screen, ready=False)
    screen = other.screen
    assert other.run.blocker["code"] == "run-active"
    assert other.run.ownBlocker["code"] == "missing-role"
    assert other.present("header.startLineRow")
    assert other.texts_at("header.startLine") == ["probe needs a channel"]
    assert not other.present("header.startWaitLine")
    assert not other.visible("header.queueNextButton").property("enabled")
    screen.shown.key(Qt.Key.Key_Return, CTRL)
    screen.shown.key(Qt.Key.Key_Return, CTRL_SHIFT)
    screen.shown.settle()
    assert queue_calls(other, "add") == []
    assert "probe" in str(other.visible("messageLine").property("text"))


def test_a_form_that_can_run_is_queued_and_the_line_waits_for_the_run(
    experiments_screen: Make,
) -> None:
    other = other_while_running(experiments_screen, ready=True)
    screen = other.screen
    assert other.run.ownBlocker == {}
    assert other.present("header.startLineRow") == []
    assert other.texts_at("header.startWaitLine") == [
        "Starts when Transfer curve ends: add it to the queue"
    ]
    assert other.visible("header.queueNextButton").property("enabled")
    screen.shown.key(Qt.Key.Key_Return, CTRL)
    screen.shown.wait_until(lambda: queue_calls(other, "add"), "the queue asked to add")


def test_there_is_one_add_to_queue_while_another_experiment_runs(
    experiments_screen: Make,
) -> None:
    other = other_while_running(experiments_screen, ready=True)
    shown = [
        h
        for path in ("header.queueNextButton", "form.addToQueueButton")
        for h in other.present(path)
        if h.property("visible")
    ]
    assert [str(h.property("text")) for h in shown] == ["Add to queue"]
    assert other.visible("header.queueNextButton").property("visible")


def test_a_form_with_no_run_going_has_its_own_add_to_queue_only(
    experiments_screen: Make,
) -> None:
    page = open_run(experiments_screen, "form")
    assert page.visible("form.addToQueueButton").property("visible")
    assert not page.present("header.queueNextButton")


def test_the_line_says_the_form_is_queued_once_it_is(experiments_screen: Make) -> None:
    other = other_while_running(experiments_screen, ready=True)
    entry = run_fake.entries(0.1)[0]
    mine = replace(
        entry, request=replace(entry.request, experiment=run_fake.RESISTANCE)
    )
    core_says(other, entries=(mine,), on=True, position=1, total=1)
    until(
        lambda: (
            other.texts_at("header.startWaitLine")
            == ["Queued: starts when Transfer curve ends"]
        ),
        what="the line to say it is queued",
    )
    assert "add it to the queue" not in " ".join(other.texts_at("header.startWaitLine"))


def waiting_with(other: PageScreen, **values: str) -> None:
    """The core's queue holds one run of the other experiment, from the form as it is."""
    entry = run_fake.entries(0.1)[0]
    mine = replace(
        entry,
        request=replace(
            entry.request,
            experiment=run_fake.RESISTANCE,
            values={**dict(other.run.values), **values},
        ),
    )
    core_says(other, entries=(mine,), on=True, position=0, total=1)


def test_the_line_stops_saying_queued_once_the_form_differs_from_the_entry(
    experiments_screen: Make,
) -> None:
    other = other_while_running(experiments_screen, ready=True)
    waiting_with(other)
    until(
        lambda: (
            other.texts_at("header.startWaitLine")
            == ["Queued: starts when Transfer curve ends"]
        ),
        what="the line say it is queued",
    )
    other.run.setValue("duration", "30")
    until(
        lambda: (
            other.texts_at("header.startWaitLine")
            == ["Starts when Transfer curve ends: add it to the queue"]
        ),
        what="the line ask to add the edited form",
    )
    waiting_with(other)
    until(
        lambda: (
            other.texts_at("header.startWaitLine")
            == ["Queued: starts when Transfer curve ends"]
        ),
        what="the line say the edited form is queued",
    )


def key_labels(page: PageScreen) -> list[str]:
    found = page.handle("").property("hints").toVariant()
    return [str(h["label"]) for h in found]


def test_the_key_bar_does_not_offer_add_to_queue_while_the_form_cannot_be_queued(
    experiments_screen: Make,
) -> None:
    other = other_while_running(experiments_screen, ready=True)
    assert key_labels(other)[0] == "add to queue"
    other.run.setValue("duration", "abc")
    until(lambda: other.run.ownBlocker.get("code") == "field", what="the field wrong")
    other.screen.shown.settle()
    assert "add to queue" not in key_labels(other)
    other.run.setValue("duration", "30")
    until(lambda: other.run.ownBlocker == {}, what="the field right")
    other.screen.shown.settle()
    assert key_labels(other)[0] == "add to queue"


def test_the_refusal_to_queue_goes_once_the_form_is_fixed(
    experiments_screen: Make,
) -> None:
    other = other_while_running(experiments_screen, ready=True)
    screen = other.screen
    other.run.setValue("duration", "abc")
    until(lambda: other.run.ownBlocker.get("code") == "field", what="the field wrong")
    screen.shown.key(Qt.Key.Key_Return, CTRL)
    until(lambda: other.present("messageLine"), what="the refusal shown")
    assert "Could not add to the queue" in str(
        other.visible("messageLine").property("text")
    )
    other.run.setValue("duration", "30")
    until(lambda: other.run.ownBlocker == {}, what="the field right")
    until(
        lambda: not other.present("messageLine"),
        what="the refusal gone",
    )


def test_an_emptied_queue_leaves_no_card_while_another_experiment_runs(
    experiments_screen: Make,
) -> None:
    other = other_while_running(experiments_screen, ready=True)
    waiting_with(other)
    until(lambda: other.present("queueCard"), what="the queue card")
    core_says(other, entries=(), on=True, position=0, total=0)
    until(lambda: other.present("queueCard") == [], what="the queue card gone")


def test_a_stop_that_finds_no_run_says_nothing(experiments_screen: Make) -> None:
    """The run ended as Ctrl+. was pressed: there was nothing to stop, which is no fault."""
    other = other_while_running(experiments_screen, ready=True)
    screen = other.screen
    other.run.refusedProblem.emit("stop", said(Problem("no-run", {"action": "stop"})))
    screen.shown.settle()
    assert not other.present("messageLine")
