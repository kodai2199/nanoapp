"""The series dialog over temperature: the controller is a row like any role, chosen and
confirmed there, and nothing is added before."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QObject, Qt
from nanoapp_core.errors import RunRefused
from nanoapp_core.runcontrol import Request
from nanoapp_core.wiring import Candidate
from nanoapp_sdk.problem import Problem
from tests.bridges_support import until
from tests.harness.experiments import Make
from tools.fakes import run as run_fake
from tests.screens.test_experiment_page_queue import (
    queue_calls,
    series_says,
    type_series,
)
from tests.screens.test_experiment_page_queue_series import (
    CTRL,
    open_repeat,
    page_of,
    repeat_dialog,
    waiting,
)

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.instruments",
    "tests.harness.experiments",
)


def run_of(entry_id: int) -> Any:
    """A waiting run of an experiment the scene offers: the queue reads its parameters."""
    request = Request("fet-sweeps:fet_sweeps:transfer_curve", {})
    return run_fake.make_entry(entry_id, request=request)


def part(page: Any, name: str) -> QObject:
    return repeat_dialog(page, name)


def test_the_controller_is_chosen_and_confirmed_in_the_dialog(
    experiments_screen: Make,
) -> None:
    page = page_of(experiments_screen)
    waiting(page, run_of(1), run_of(2))
    page.screen.fake.live.fits["TemperatureController"] = [
        Candidate("cryo:sample", "cryostat")
    ]
    page.screen.seams.queues[-1].shared = ("temperature",)
    series_says(page, ((80.0, 120.0), None))
    open_repeat(page, 2)
    type_series(page, "80, 120")
    confirm = part(page, "controllerConfirm")
    until(lambda: confirm.property("visible") is True, what="the controller asked for")
    dialog = repeat_dialog(page)
    # one controller only: still not taken
    assert (confirm.property("enabled"), dialog.property("good")) == (False, False)

    page.screen.shown.key(Qt.Key.Key_Tab)  # from the values to the controller's box
    for key in (Qt.Key.Key_Space, Qt.Key.Key_Down, Qt.Key.Key_Return):
        page.screen.shown.key(key)
    until(lambda: confirm.property("enabled") is True, what="a channel to confirm")
    assert dialog.property("good") is False
    confirm.forceActiveFocus(Qt.FocusReason.TabFocusReason)
    page.screen.shown.settle()
    page.screen.shown.key(Qt.Key.Key_Space)
    until(lambda: dialog.property("good") is True, what="confirmed")
    assert confirm.property("visible") is False
    # held on the instruments as a page holds a role, so its limits are asked for
    bound = [args[:2] for args in page.screen.fake.live.called("bind_scope")]
    scope = "fet-sweeps:fet_sweeps:transfer_curve#temperature"
    assert (scope, {"temperature": "cryo:sample"}) in bound
    instruments = page.screen.shown.bridges.instruments
    unlimited = {"cryo:sample": {"accepted": False, "remaining": -1}}
    instruments.assign(noLimits=unlimited)
    until(lambda: dialog.property("good") is False, what="no limits, no series")
    instruments.assign(noLimits={})
    page.screen.shown.key(Qt.Key.Key_Return, CTRL)
    until(lambda: queue_calls(page, "repeat_series"), what="the series")
    assert "cryo:sample" in queue_calls(page, "repeat_series")[0]
    # the dialog gone, the controller is let go
    until(
        lambda: (scope,) in page.screen.fake.live.called("unbind_scope"),
        what="let go",
    )


def test_new_instruments_are_told_once_what_the_page_and_the_dialog_hold(
    experiments_screen: Make,
) -> None:
    page = page_of(experiments_screen)
    waiting(page, run_of(1), run_of(2))
    live = page.screen.fake.live
    live.fits["TemperatureController"] = [Candidate("cryo:sample", "cryostat")]
    page.screen.seams.queues[-1].shared = ("temperature",)
    series_says(page, ((80.0, 120.0), None))
    open_repeat(page, 2)
    page.screen.shown.key(Qt.Key.Key_Tab)
    for key in (Qt.Key.Key_Space, Qt.Key.Key_Down, Qt.Key.Key_Return):
        page.screen.shown.key(key)
    page.screen.shown.settle()
    instruments = page.screen.shown.bridges.instruments

    def bound() -> list[str]:
        return sorted(args[0] for args in live.called("bind_scope"))

    before = bound()
    instruments.assign(active=False)  # closed, then opened again
    instruments.assign(active=True)
    for _ in range(3):  # what follows says more of the same instruments
        instruments.instrumentsChanged.emit()
    page.screen.shown.settle()
    new = bound()
    for scope in before:
        new.remove(scope)
    page_scope = page.screen.shown.bridges.run.connections._scope
    assert new == sorted([page_scope, f"{run_of(1).request.experiment}#temperature"])


def test_a_refused_series_keeps_the_dialog_open_until_one_is_accepted(
    experiments_screen: Make,
) -> None:
    page = page_of(experiments_screen)
    waiting(page, run_of(1), run_of(2))
    page.screen.seams.queues[-1].shared = ("vds",)
    series_says(page, ((0.1, 0.2), None))
    open_repeat(page, 2)
    type_series(page, "0.1, 0.2")
    dialog, still = repeat_dialog(page), page.screen.seams.queues[-1]

    def refused(*args: Any, **kwargs: Any) -> None:
        raise RunRefused("no", (), {"vds": Problem("series-empty")})

    still.repeat_series = refused
    page.screen.shown.key(Qt.Key.Key_Return, CTRL)
    line = repeat_dialog(page, "errorLabel")
    until(lambda: line.property("visible") is True, what="the refusal in the dialog")
    assert dialog.property("opened") is True and line.property("text")
    del still.repeat_series
    until(lambda: dialog.property("good") is True, what="it can be tried again")
    page.screen.shown.key(Qt.Key.Key_Return, CTRL)
    until(lambda: dialog.property("opened") is False, what="accepted, so shut")
    assert queue_calls(page, "repeat_series")


def test_a_controller_confirmed_elsewhere_is_refused_and_shown_in_the_dialog(
    experiments_screen: Make,
) -> None:
    page = page_of(experiments_screen)
    waiting(page, run_of(1), run_of(2))
    page.screen.fake.live.fits["TemperatureController"] = [
        Candidate("cryo:sample", "cryostat"),
        Candidate("cold:sample", "cryostat"),
    ]
    page.screen.seams.queues[-1].shared = ("temperature",)
    series_says(page, ((80.0, 120.0), None))
    open_repeat(page, 2)
    type_series(page, "80, 120")
    dialog, queue = repeat_dialog(page), page.screen.shown.bridges.queue
    queue.lookController(True, [1, 2], "cryo:sample")
    queue.confirmController()
    until(lambda: dialog.property("good") is True, what="confirmed")
    # the same runs' controller is confirmed again behind the dialog
    queue._controller.confirm([run_of(1).request.experiment], "cold:sample")
    page.screen.shown.key(Qt.Key.Key_Return, CTRL)
    line = repeat_dialog(page, "errorLabel")
    until(lambda: line.property("visible") is True, what="the refusal in the dialog")
    assert dialog.property("opened") is True
    assert queue.controller["pick"]["channel"] == "cold:sample"
    assert not queue_calls(page, "repeat_series")
    until(lambda: dialog.property("good") is True, what="the new one, shown")
    page.screen.shown.key(Qt.Key.Key_Return, CTRL)
    until(lambda: queue_calls(page, "repeat_series"), what="the series")
    assert "cold:sample" in queue_calls(page, "repeat_series")[0]
