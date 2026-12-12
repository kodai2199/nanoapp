"""What the safety review of `RunControl` asked for: a Stop is never lost, the ending's
order and guards, an exception after the run exists, `busy`, leaving without blocking,
notes that never wait, and callbacks that misbehave. Real workers on the test plugins;
events, never fixed sleeps. The rig and the bundle are those of test_runcontrol.py.
"""

import dataclasses
import importlib.util
import logging
import threading
from pathlib import Path

import pytest

from nanoapp_core import runcontrol
from nanoapp_core.runcontrol import Guard, Request, RunControl
from nanoapp_core.errors import RunRefused, Refused, StoppedBeforeStart
from nanoapp_core.runstate import RunState
from nanoapp_core.runner import Runner

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "test_runcontrol_for_review", HERE / "test_runcontrol.py"
)
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

# fixtures and helpers of the base file, under the names pytest looks for
control = base.control
make_rig = base.make_rig
token = base.token
short_waits = base.short_waits
until = base.until
support = base.support
WAIT = base.WAIT
ref = base.ref
tagged = base.tagged
long_run = base.long_run


def endless():
    return long_run(stop=200)  # a run that only a Stop (or the end of 200 steps) ends


# 1. a Stop is never lost, whatever the moment


@pytest.mark.parametrize(
    "where", ["loan", "runner", "guard", "save", "before-start", "after-start"]
)
def test_a_stop_is_never_lost(control, monkeypatch, where):
    holder = {}

    def save(request):
        if where == "save":
            assert holder["b"].rc.stop()
        return holder["b"].save(request)

    b = control(save=save)
    holder["b"] = b
    if where == "loan":
        real_lend = b.spy.lend

        def lend(roles, **kwargs):
            loan = real_lend(roles, **kwargs)
            assert b.rc.stop()
            return loan

        b.spy.lend = lend
    if where == "runner":
        real_init = Runner.__init__

        def init(self, *args, **kwargs):
            real_init(self, *args, **kwargs)
            assert b.rc.stop()

        monkeypatch.setattr(Runner, "__init__", init)
    if where == "guard":
        real_open = Guard.open

        def open_(self):
            real_open(self)
            assert b.rc.stop()

        monkeypatch.setattr(Guard, "open", open_)
    if where in ("before-start", "after-start"):
        real_start = Runner.start

        def start(self, *args, **kwargs):
            if where == "before-start":
                assert b.rc.stop()  # the runner's own start forgets it
            run = real_start(self, *args, **kwargs)
            if where == "after-start":
                assert b.rc.stop()
            return run

        monkeypatch.setattr(Runner, "start", start)
    if where in ("before-start", "after-start"):
        b.rc.start(endless())
        result = b.rc.wait(WAIT)
        assert result is not None and result.state is RunState.ABORTED and result.safe
        b.settled()
        assert b.spy.given == [result]
        return
    with pytest.raises(StoppedBeforeStart):
        b.rc.start(endless())
    b.settled()
    assert b.spy.given == [None]  # nothing began: nothing was set
    assert b.rc.view().state == "idle" and not b.rc.view().busy
    assert base.filemeter.voltages(b.tmp_path / "m") == []
    assert b.rc.wait(0) is None


# 2. the ending: its order, its guards, its callbacks


def test_the_loan_is_back_before_a_slow_on_change_is_asked(control):
    b = control()
    gate = threading.Event()

    def slow():
        if b.rc.view().state in ("done", "aborted", "failed"):
            gate.wait(WAIT)

    b.rc._on_change = slow
    b.rc.start(tagged())
    try:
        until(
            lambda: "loan back" in b.order and "released" in b.order,
            "the loan back while the window's on_change blocks",
        )
    finally:
        gate.set()
    b.rc.wait(WAIT)
    b.settled()


def test_a_step_that_raises_never_skips_a_later_one(control, monkeypatch):
    b = control()
    told = []
    b.rc.on_ended(told.append)
    real_lend = b.spy.lend

    def lend(roles, **kwargs):
        loan = real_lend(roles, **kwargs)

        def give_back(result=None, **more):
            loan.give_back(result, **more)
            raise RuntimeError("give_back broke")

        return dataclasses.replace(loan, give_back=give_back)

    b.spy.lend = lend
    real_close = Runner.close

    def close(runner):
        real_close(runner)
        raise RuntimeError("close broke")

    monkeypatch.setattr(Runner, "close", close)

    def boom(folder, kinds):
        raise RuntimeError("exports broke")

    monkeypatch.setattr(runcontrol.export, "after_run", boom)
    b.rc.start(tagged())
    result = b.rc.wait(WAIT)
    assert result.state is RunState.DONE and told == [result]
    b.settled()
    view = b.rc.view()
    assert not view.busy and view.exported == ()
    assert any("exports broke" in text for text in view.export_problems)


def test_callbacks_that_raise_are_logged_once_and_change_nothing(control, caplog):
    b = control()

    def boom(*args):
        raise RuntimeError("the window broke")

    b.rc._on_change, b.rc._on_points, b.rc._on_log = boom, boom, boom
    b.rc.on_ended(boom)
    with caplog.at_level(logging.WARNING, logger="nanoapp.core.runcontrol"):
        b.rc.start(Request(ref("prints"), {}))
        result = b.rc.wait(WAIT)
        b.settled()
    assert result.state is RunState.DONE and b.rc.view().state == "done"
    labels = ("on_change", "on_points", "on_log", "ending listener")
    until(  # the listener's turn comes just after the ending is settled
        lambda: all(
            any(label in record.getMessage() for record in list(caplog.records))
            for label in labels
        ),
        "every callback to be logged",
    )
    texts = [record.getMessage() for record in caplog.records]
    for label in labels:
        assert sum(label in text for text in texts) == 1, (label, texts)


def test_the_free_listener_is_called_once_after_the_ending_listeners_returned(control):
    b = control()
    seen = []
    b.rc.on_ended(lambda result: seen.append("ended"))
    b.rc.on_free(lambda: seen.append(("free", b.rc._active, b.rc.view().busy)))
    b.rc.start(tagged())
    b.rc.wait(WAIT)
    until(lambda: len(seen) >= 2, "the free call")
    b.settled()
    assert seen == ["ended", ("free", False, False)]


def test_the_free_listener_is_not_called_when_a_listeners_start_took_over(control):
    b = control()
    told, freed = [], []
    b.rc.on_ended(told.append)

    def again(result):
        if len(told) == 1:
            b.rc.start(tagged())

    b.rc.on_ended(again)
    b.rc.on_free(lambda: freed.append(len(told)))
    b.rc.start(tagged())
    until(lambda: freed, "the free call")
    assert freed == [2]  # only after the second run's ending, never the first's
    assert len(told) == 2


# 3. once the run exists, only the runner ends it


def test_an_exception_after_runner_start_stops_the_run_and_the_runner_ends_it(
    control, monkeypatch
):
    b = control()
    caller = threading.get_ident()
    real = RunControl._note_folder

    def note(self, go):
        if threading.get_ident() == caller:
            raise RuntimeError("the folder broke")
        return real(self, go)

    monkeypatch.setattr(RunControl, "_note_folder", note)
    with pytest.raises(RuntimeError):
        b.rc.start(endless())
    result = b.rc.wait(WAIT)
    assert result is not None and result.state is RunState.ABORTED and result.safe
    b.settled()
    assert b.spy.given == [result]  # the real result, never "nothing began"
    assert b.rc.view().state == "aborted"


def test_a_finishing_thread_that_cannot_start_is_replaced_by_the_caller(
    control, monkeypatch
):
    b = control()

    def launch(self, go):
        raise RuntimeError("no more threads")

    monkeypatch.setattr(RunControl, "_launch", launch)
    with pytest.raises(RuntimeError):
        b.rc.start(endless())
    result = b.rc.wait(0)  # the caller waited for the ending itself
    assert result is not None and result.state is RunState.ABORTED
    b.settled()
    assert b.spy.given == [result]


# 4. busy


def test_busy_lasts_until_the_loan_is_back_the_pc_released_and_the_runner_closed(
    control, monkeypatch
):
    b = control()
    assert b.rc.view().busy is False
    stuck = threading.Event()
    real = Runner.close

    def close(runner):
        assert stuck.wait(WAIT)
        real(runner)

    monkeypatch.setattr(Runner, "close", close)
    b.rc.start(tagged())
    assert b.rc.view().busy
    view = b.wait_view(lambda v: v.state == "done", "done")
    assert view.busy  # done, and the runner is not closed yet
    with pytest.raises(RunRefused) as caught:
        b.rc.start(tagged())
    assert [x.code for x in caught.value.blockers] == ["run-active"]
    stuck.set()
    until(lambda: not b.rc.view().busy, "the ending to be over")
    assert b.rc.view().state == "done"

    def accepted():  # `busy` is false just before the ending listeners return
        try:
            b.rc.start(tagged())
        except RunRefused:
            return False
        return True

    until(accepted, "a new run to be accepted")
    assert b.rc.wait(WAIT) is not None
    until(lambda: not b.rc.view().busy, "the second ending")
    assert len(b.spy.given) == 2


# 5. leaving without blocking


def test_begin_close_returns_at_once_and_close_waits_only_as_long_as_it_is_told(
    control, monkeypatch
):
    b = control()
    stuck = threading.Event()
    real = Runner.close

    def close(runner):
        assert stuck.wait(WAIT)
        real(runner)

    monkeypatch.setattr(Runner, "close", close)
    b.rc.start(endless())
    b.voltage()
    caller = threading.Thread(target=b.rc.begin_close)
    caller.start()
    caller.join(WAIT)
    assert not caller.is_alive()
    assert b.rc.close(0.2) is False  # the runner cannot close: not over
    assert b.rc.view().busy and b.spy.reclaims == []  # close never reclaims
    with pytest.raises(RunRefused):
        b.rc.start(tagged())
    stuck.set()
    assert b.rc.close(WAIT) is True and b.rc.close() is True
    assert b.rc.view().state == "aborted" and not b.rc.view().busy
    assert b.spy.reclaims == []
    b.settled()


def test_nothing_is_told_to_the_window_after_close_returned_true(control):
    b = control()
    b.rc.start(tagged())
    assert b.rc.close(WAIT) is True
    told = len(b.views)
    b.rc.wait(WAIT)
    assert len(b.views) == told


@pytest.mark.parametrize("how", ["close", "begin_close"])
def test_closing_from_many_threads_races_the_natural_ending(control, how):
    b = control()
    b.rc.start(tagged())
    threads = [threading.Thread(target=getattr(b.rc, how)) for _ in range(3)]
    threads.append(threading.Thread(target=b.rc.close, args=(WAIT,)))
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(WAIT)
    assert b.rc.wait(WAIT) is not None
    assert b.rc.close(WAIT) is True
    b.settled()


def test_two_starts_racing_exactly_one_wins(control):
    b = control()
    barrier = threading.Barrier(2)
    outcomes = []

    def go():
        barrier.wait(WAIT)
        try:
            outcomes.append(("ok", b.rc.start(endless())))
        except RunRefused as error:
            outcomes.append(("refused", [x.code for x in error.blockers]))

    threads = [threading.Thread(target=go) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(WAIT)
    assert sorted(kind for kind, _ in outcomes) == ["ok", "refused"]
    assert [d for k, d in outcomes if k == "refused"] == [["run-active"]]
    assert len(b.spy.loans) == 1
    assert b.rc.stop()
    b.rc.wait(WAIT)
    b.settled()


# 6. notes never wait


def test_notes_after_a_run_do_not_wait_and_a_failure_is_a_warning(control, monkeypatch):
    b = control()
    b.rc.start(tagged())
    b.rc.wait(WAIT)
    b.settled()
    gate, calls = threading.Event(), []

    def slow(folder, notes):
        calls.append(notes)
        assert gate.wait(WAIT)
        raise OSError("the disk is full")

    monkeypatch.setattr(runcontrol.datafolder, "set_notes", slow)
    b.rc.set_notes("late")  # returns although the writer is blocked
    assert b.rc.view().request.notes == "late"
    gate.set()
    b.wait_log("could not be saved")
    until(lambda: b.rc.view().request.notes == "first", "the notes to be put back")
    lines = [line for _, line in b.logs if "could not be saved" in line["text"]]
    assert lines[0]["level"] == "warning" and "disk is full" in lines[0]["text"]
    assert calls == ["late"]


def test_the_runners_notes_are_refused_when_the_record_cannot_take_them(control):
    b = control()
    b.rc.start(endless())
    b.voltage()
    runner = b.rc._go.runner
    runner._run.writer.close(state="aborted")  # the record closes behind its back
    with pytest.raises(Refused):
        runner.set_notes("would be lost")
    assert b.rc.stop()
    b.rc.wait(WAIT)
    b.settled()


# 9. held lines of a refused run


def test_core_lines_held_back_for_a_refused_run_reach_on_log_with_no_run(
    control, monkeypatch
):
    b = control(why="no inhibitor")
    real_open = Guard.open

    def open_(self):
        real_open(self)
        assert b.rc.stop()

    monkeypatch.setattr(Guard, "open", open_)
    with pytest.raises(StoppedBeforeStart):
        b.rc.start(endless())
    b.settled(held=False)
    b.wait_log("Could not keep this PC awake: no inhibitor")
    runs = [r for r, line in b.logs if "Could not keep" in line["text"]]
    assert runs == [None]


# 4. the exports after the ending: the view says so, and leaving does not lose them


def slow_exports(monkeypatch):
    """`export.after_run` held back until `gate` is set; `begun` says it was called."""
    gate, begun = threading.Event(), threading.Event()
    real = runcontrol.export.after_run

    def slow(folder, kinds):
        begun.set()
        assert gate.wait(WAIT)
        return real(folder, kinds)

    monkeypatch.setattr(runcontrol.export, "after_run", slow)
    return gate, begun


def test_the_view_says_the_exports_are_being_written(control, monkeypatch):
    b = control()
    gate, begun = slow_exports(monkeypatch)
    b.rc.start(tagged())
    try:
        view = b.wait_view(lambda v: v.exporting, "the exports to begin")
        assert begun.wait(WAIT) and view.state == "done" and not view.busy
        assert view.exported == () and view.export_problems == ()
    finally:
        gate.set()
    view = b.wait_view(lambda v: not v.exporting and v.exported, "the exports written")
    assert [p.suffix for p in view.exported] == [".csv"] and all(
        p.exists() for p in view.exported
    )
    assert not any(v.exporting and v.state == "running" for v in b.views)
    b.settled()


def test_a_run_whose_settings_ask_for_no_export_is_never_exporting(
    control, monkeypatch
):
    b = control()
    b.rc._exports = lambda: []
    called = []
    monkeypatch.setattr(
        runcontrol.export, "after_run", lambda f, k: called.append(k) or ([], [])
    )
    b.rc.start(tagged())
    b.settled()
    assert b.rc.wait(WAIT) is not None and not b.rc.view().exporting
    assert not any(v.exporting for v in b.views)
    assert b.rc.view().exported == ()


def test_exports_that_raise_end_exporting_and_say_why(control, monkeypatch):
    b = control()

    def boom(folder, kinds):
        raise RuntimeError("exports broke")

    monkeypatch.setattr(runcontrol.export, "after_run", boom)
    b.rc.start(tagged())
    view = b.wait_view(
        lambda v: v.state == "done" and not v.exporting and v.export_problems,
        "the failed exports",
    )
    assert any("exports broke" in text for text in view.export_problems)
    b.settled()


def test_leaving_while_the_exports_are_written_never_waits_past_the_grace_and_loses_nothing(
    control, monkeypatch, caplog
):
    b = control()
    monkeypatch.setattr(runcontrol, "_OVER_GRACE", 0.3)
    gate, begun = slow_exports(monkeypatch)
    b.rc.start(tagged())
    assert begun.wait(WAIT)
    go = b.rc._go
    with caplog.at_level(logging.WARNING, logger="nanoapp.core.runcontrol"):
        # the ending (loan back, runner closed) is done: close answers within the grace
        assert b.rc.close(WAIT) is True
    assert b.rc.view().exporting and b.rc.view().state == "done"
    assert any("still being written" in r.getMessage() for r in caplog.records)
    assert not any(support.alive(p) for p in b.rc._experiment_pids(go, go.runner))
    gate.set()  # the writer goes on by itself: finished, never dropped
    assert b.rc.wait(WAIT) is not None
    view = b.rc.view()
    assert not view.exporting and [p.suffix for p in view.exported] == [".csv"]
    assert all(p.exists() for p in view.exported)
    b.settled()


def test_a_control_closed_while_the_exports_are_written_ends_its_threads_when_they_finish(
    control, monkeypatch
):
    b = control()
    monkeypatch.setattr(runcontrol, "_OVER_GRACE", 0.3)
    gate, begun = slow_exports(monkeypatch)
    b.rc.start(tagged())
    assert begun.wait(WAIT)
    assert b.rc.close(WAIT) is True  # answers within the grace, exports still held
    assert b.rc._actor.threads()  # the last step is still to come
    gate.set()
    until(
        lambda: (
            not (
                b.rc._actor.threads() or b.rc._notifier.threads() or b.rc._io.threads()
            )
        ),
        "the control's threads to end with the last step",
    )
