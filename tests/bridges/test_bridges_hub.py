"""The run hub: one run control for as long as the project's live bench (M6 step 8a)."""

import threading
import time
from pathlib import Path

from nanoapp.bridges._hub import ABANDON_REASON
from nanoapp_core.runner import SaveTo

from tests.bridges_support import enter_project, settle, until
from tests.run_support import FakeControls, RunSet
from tools.fakes.run import make_view
from tests.bridges.test_bridges_bench_notifier import reaches_qobject

pytest_plugins = ("tests.bridges_support", "tests.run_support")


def open_project(rs: RunSet, name: str = "g") -> None:
    enter_project(rs.base, name)
    until(
        lambda: rs.base.bench.active and rs.controls.made,
        what="the bench and its control",
    )


def test_the_control_is_made_after_the_bench_opened_and_closed_before_it_closes(
    run_set: RunSet,
) -> None:
    open_project(run_set)
    assert run_set.controls.order == ["live opened", "control made"]

    run_set.base.shell.leaveProject()
    until(lambda: run_set.live.live.closed.is_set(), what="the close")

    assert run_set.controls.order == [
        "live opened",
        "control made",
        "control begin_close",
        "control closed",
        "live closing",
    ]
    assert run_set.base.bench.hub.control is None


def test_no_project_means_no_control(run_set: RunSet) -> None:
    assert run_set.base.bench.hub.control is None
    assert run_set.base.context.active_runs() == []


def test_the_going_runs_folder_is_what_active_runs_answers(
    run_set: RunSet, tmp_path: Path
) -> None:
    open_project(run_set)
    control = run_set.controls.control
    assert run_set.base.context.active_runs() == []

    control.current = make_view(state="running", busy=True, folder=tmp_path / "run")
    assert run_set.base.context.active_runs() == [tmp_path / "run"]

    control.current = make_view(state="done", busy=False, folder=tmp_path / "run")
    assert run_set.base.context.active_runs() == []


def test_save_and_exports_come_from_the_shell(run_set: RunSet) -> None:
    open_project(run_set, "ab")
    kwargs = run_set.controls.control.kwargs
    request = type("R", (), {"name": "n", "sample": "s", "notes": "t"})()

    saved = kwargs["save"](request)

    user = run_set.base.shell.current_user()
    assert isinstance(saved, SaveTo)
    assert saved.project == user.folder / "ab" and saved.project_name == "ab"
    assert saved.user == {"folder": user.folder.name, "name": user.settings.name}
    assert (saved.name, saved.sample, saved.notes) == ("n", "s", "t")
    assert tuple(kwargs["exports"]()) == ("csv", "png")


def test_the_callbacks_the_control_holds_reach_no_qobject(run_set: RunSet) -> None:
    open_project(run_set)
    kwargs = run_set.controls.control.kwargs
    for name in ("on_change", "on_points", "on_log", "save", "exports"):
        assert not reaches_qobject(kwargs[name]), name


def test_callbacks_from_a_thread_are_heard_on_the_window_thread(
    run_set: RunSet,
) -> None:
    open_project(run_set)
    heard: list[tuple[str, int]] = []
    feed = run_set.run._feed
    feed.points.connect(lambda run, points: heard.append((run, threading.get_ident())))
    kwargs = run_set.controls.control.kwargs

    worker = threading.Thread(target=lambda: kwargs["on_points"]("r1", [{"a": 1}]))
    worker.start()
    worker.join()
    until(lambda: heard, what="the points")

    assert heard == [("r1", threading.get_ident())]


def test_quitting_ends_the_going_run_before_the_bench_and_within_the_wait(
    run_set: RunSet,
) -> None:
    open_project(run_set)
    control = run_set.controls.control
    control.current = make_view(state="running", busy=True)
    control.close_result = False
    gate = threading.Event()
    control.close_gate = gate
    started = time.monotonic()

    run_set.base.bench.shutdown(1.0)

    assert time.monotonic() - started < 1.0 + 4.0
    gate.set()
    assert control.closed_with == [1.0]  # the wait is the whole budget the run gets
    assert control.called("abandon") == [(ABANDON_REASON, "force")]
    assert run_set.controls.order.index(
        "control closed"
    ) < run_set.controls.order.index("live closing")


def test_a_run_that_ends_in_time_is_not_abandoned(run_set: RunSet) -> None:
    open_project(run_set)
    run_set.base.bench.shutdown(30.0)
    assert not run_set.controls.control.called("abandon")
    settle()


def test_a_control_that_cannot_be_made_leaves_the_bench_alone(run_set: RunSet) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise RuntimeError("no control")

    run_set.base.context.control_factory = refuse
    enter_project(run_set.base, "g")
    until(lambda: run_set.base.bench.active, what="the bench")
    assert run_set.base.bench.hub.control is None


def test_a_context_that_already_has_active_runs_keeps_them(bench_set: object) -> None:
    from nanoapp.bridges.bench import Bench
    from nanoapp.bridges.context import AppContext

    context = bench_set.context  # type: ignore[attr-defined]
    assert isinstance(context, AppContext) and isinstance(bench_set.bench, Bench)  # type: ignore[attr-defined]
    assert context.active_runs == bench_set.bench.hub.active_runs  # type: ignore[attr-defined]


def test_the_fake_controls_are_plain(controls: FakeControls) -> None:
    assert controls.made == []
