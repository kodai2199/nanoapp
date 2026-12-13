"""Leaving in the app itself: the window's close event with a run going, and `Running.close` with a
run going stay within their budget and keep the order (queue, control, bench). M6 step 8b."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from nanoapp.bridges import AppContext
from nanoapp.bridges._hub import ABANDON_REASON
from nanoapp.bridges.bench.bridge import RUN_WAIT
from nanoapp_core.names import SystemFolders
from nanoapp_core.settings import AppSettings
from tests.bridges_support import FakeFactory, until
from tests.queue_support import FakeQueues
from tools.fakes.run import make_entry
from tests.run_support import FakeControls
from tests.bridges_support import make_user

pytest_plugins = ("tests.bridges_support", "tests.run_support", "tests.queue_support")


def opened(start_app: Any, tmp_path: Path) -> tuple[Any, FakeControls, Any]:
    """The app on fakes, a project open with a run going and two entries waiting."""
    fake, controls = FakeFactory(), FakeControls()

    def mark(live: Any) -> None:
        closed = live.close

        def close(*args: Any, **kwargs: Any) -> Any:
            controls.order.append("live closing")
            return closed(*args, **kwargs)

        live.close = close

    fake.setup = mark
    queues = FakeQueues(controls.order)
    folders = SystemFolders(
        settings=tmp_path / "cfg", logs=tmp_path / "logs", documents=tmp_path / "docs"
    )
    context = AppContext(
        folders,
        AppSettings(data_folder=tmp_path / "data"),
        app_root=None,
        live_factory=fake,
        control_factory=controls,
        queue_factory=queues,
    )
    shown = start_app(context=context)
    bridges = shown.running.bridges
    folder = make_user(bridges, "u")
    assert bridges.shell.chooseUser(folder)
    user = context.data_folder.user(folder)
    made = context.data_folder.project_folder(user, "g")
    bridges.projects.refresh()
    assert bridges.shell.chooseProject(made.relative_to(user.folder).as_posix())
    until(
        lambda: bridges.bench.active and controls.made and queues.made,
        what="the project",
    )
    controls.control.show(
        busy=True, state="running", title="Transfer curve", started=1.0, run="r1"
    )
    queues.queue.show(entries=(make_entry(1), make_entry(2)), on=True)
    until(lambda: bridges.run.busy, what="the run going")
    return shown, controls, fake


def test_the_windows_close_with_a_run_going_asks_and_then_closes(
    qapp: Any, start_app: Any, tmp_path: Path
) -> None:
    shown, controls, fake = opened(start_app, tmp_path)
    run = shown.running.bridges.run
    window = shown.running.window
    assert window.close() is False  # held: the run is asked about first
    assert window.isVisible() and run.leaving == "asking"
    assert run.leaveFacts == {
        "running": True,
        "title": "Transfer curve",
        "waiting": 2,
        "queueOn": True,
    }
    assert fake.live.called("zero") == []
    run.leaveConfirm()
    assert run.leaving == "stopping" and window.isVisible()
    controls.control.show(
        busy=False, state="stopped", title="Transfer curve", started=1.0
    )
    until(lambda: not window.isVisible(), what="the window closed")
    order = controls.order
    assert order.index("queue cleared") < order.index("control begin_close")
    assert order.index("control begin_close") < order.index("live closing")
    assert fake.live.closed.is_set()


def test_running_close_with_a_run_going_keeps_its_budget_and_order(
    qapp: Any, start_app: Any, tmp_path: Path
) -> None:
    """The run does not end and the control's `close` blocks: `close(run_wait)` waits `run_wait`
    s for the control, abandons the run by force and closes the bench after it."""
    shown, controls, fake = opened(start_app, tmp_path)
    block = threading.Event()
    controls.control.close_gate = block
    controls.control.close_result = False
    started = time.monotonic()
    shown.running.close(run_wait=1.0)
    elapsed = time.monotonic() - started
    block.set()
    assert 0.9 < elapsed < 5.0, elapsed
    order = controls.order
    assert order.index("queue closed") < order.index("control closed")
    assert order.index("control abandoned") < order.index("live closing")
    assert controls.control.closed_with[0] == 1.0
    assert controls.control.called("abandon") == [(ABANDON_REASON, "force")]
    assert fake.live.closed.is_set()


def test_running_closes_with_ten_seconds_for_a_run_still_going(
    qapp: Any, start_app: Any, tmp_path: Path
) -> None:
    """The forced path (`--check`, a signal, tests): the window's own close went through the
    gate, so a run still going is rare; it gets `RUN_WAIT` (10 s), then `abandon(force=True)`."""
    shown, controls, fake = opened(start_app, tmp_path)
    controls.control.close_result = False  # the fake returns at once: no real wait here
    shown.running.close()
    assert RUN_WAIT == 10.0
    assert controls.control.closed_with == [RUN_WAIT]
    assert controls.control.called("abandon") == [(ABANDON_REASON, "force")]
    assert fake.live.closed.is_set()
