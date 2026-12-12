"""What the review of the queue, the run controller and the lending under them asked for.

The invariant (a start refused "run-active" is always followed by a call of the ending
listeners), the queue never dropping an ending or a Stop, `abandon`, a run that begun never
ending as "nothing began", the run a loan reads. Fake control for the queue's own logic; real
control and real workers where a rule needs them. Events and seams, never fixed sleeps.
"""

from __future__ import annotations

import dataclasses
import importlib.util
import logging
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from nanoapp_core import runcontrol
from nanoapp_core.errors import BenchRefused, RunRefused, StoppedBeforeStart
from nanoapp_core.runcontrol import Request
from nanoapp_core.runqueue import RunQueue
from nanoapp_core.runstate import RunState, RunResult
from nanoapp_core.runner import Runner, RunSettings

HERE = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


review = _load(
    "test_runcontrol_review_for_queue_review",
    HERE / "test_runcontrol_stop_and_ending.py",
)
queue_tests = _load("test_runqueue_for_queue_review", HERE / "test_runqueue.py")
lend_review = _load(
    "test_lend_review_for_queue_review", HERE / "test_lend_never_leaves_undone.py"
)
control = review.control
make_rig = review.make_rig
token = review.token
short_waits = review.short_waits
until = review.until
WAIT = review.WAIT
tagged = review.tagged
endless = review.endless
ref = review.ref
support = review.base.support
FakeControl = queue_tests.FakeControl
sweep = queue_tests.sweep
NOAWAKE = lambda *a, **k: (None, None)  # noqa: E731


@pytest.fixture(autouse=True)
def _close_the_queues(monkeypatch):
    """Every queue a test makes is closed after it (a queue has two threads of its own)."""
    real, made = RunQueue, []

    def make(*args, **kwargs):
        made.append(real(*args, **kwargs))
        return made[-1]

    monkeypatch.setitem(globals(), "RunQueue", make)
    yield
    for queue in made:
        queue.close()


def ended(state=RunState.DONE, safe=True):
    return RunResult(
        "r", state, None, None, safe, () if safe else ("m: not zero",), None
    )


# the invariant -----------------------------------------------------------------------


def test_a_start_between_the_end_and_the_listeners_is_refused_run_active(control):
    b = control()
    inside, release, seen = threading.Event(), threading.Event(), []

    def listener(result):
        seen.append(b.rc.view().busy)  # busy is false before the listeners are called
        inside.set()
        assert release.wait(WAIT)

    b.rc.on_ended(listener)
    b.rc.start(tagged())
    assert inside.wait(WAIT)
    assert seen == [False]
    with pytest.raises(RunRefused) as caught:
        b.rc.start(tagged())
    assert [x.code for x in caught.value.blockers] == ["run-active"]
    assert "run-active" in [x.code for x in b.rc.check(tagged())[2]]
    release.set()
    until(lambda: not b.rc._active, "the listeners to return")
    b.rc.start(tagged())  # and now it starts
    assert b.rc.wait(WAIT) is not None


def test_a_listener_may_start_the_next_run_from_its_own_thread(control):
    b = control()
    ids = []

    def again(result):
        if not ids:
            ids.append(b.rc.start(tagged()))

    b.rc.on_ended(again)
    b.rc.start(tagged())
    until(lambda: ids and len(b.spy.given) == 2, "the second run to end")
    until(lambda: not b.rc.view().busy and not b.rc._active, "the control to be free")


def test_a_start_refused_before_the_loan_is_followed_by_a_listener_call(control):
    b = control()
    inside, release, told = threading.Event(), threading.Event(), []
    real = b.spy.lend

    def lend(roles, **kwargs):
        inside.set()
        assert release.wait(WAIT)
        raise BenchRefused("busy", "x")

    b.spy.lend = lend
    b.rc.on_ended(told.append)
    out = []

    def first():
        try:
            b.rc.start(tagged())
        except RunRefused as error:
            out.append(error)

    thread = threading.Thread(target=first)
    thread.start()
    assert inside.wait(WAIT)
    with pytest.raises(RunRefused) as caught:
        b.rc.start(tagged())
    assert [x.code for x in caught.value.blockers] == ["run-active"]
    release.set()
    thread.join(WAIT)
    until(lambda: told, "the listeners to be called")
    assert told == [None] and len(out) == 1
    b.spy.lend = real
    until(lambda: not b.rc._active, "the control to be free")


def test_a_bench_lent_to_someone_else_is_not_a_run_going(control):
    b = control()
    foreign = b.rig.live.lend(["gate", "drain"])
    try:
        assert "run-active" not in [x.code for x in b.rc.check(tagged())[2]]
        with pytest.raises(RunRefused) as caught:
            b.rc.start(tagged())
        assert "run-active" not in [x.code for x in caught.value.blockers]
    finally:
        foreign.give_back(None)


# queue: an ending or a Stop meeting the queue's own start ----------------------------


class Busy(FakeControl):
    """`view()` ends the run going (as a listener would) and then says busy: the queue
    looked just before the ending."""

    trigger = None

    def view(self):
        if self.trigger is not None:
            state, self.trigger = self.trigger, None
            self.end(state)
            return SimpleNamespace(request=None, busy=True)
        return SimpleNamespace(request=None, busy=False)


def test_a_stop_arriving_while_the_start_answers_busy_holds_stopped():
    c = Busy()
    q = RunQueue(c, keep_awake=NOAWAKE)
    q.add(sweep(vds=0.1))
    q.add(sweep(vds=0.2))
    q.run()
    c.trigger = RunState.ABORTED
    q.run()
    view = q.view()
    assert view.held == ("stopped", ()) and not view.on
    assert len(view.entries) == 1
    c.end(RunState.DONE)  # a later ending of any run feeds nothing
    assert len(c.started) == 1 and q.view().held == ("stopped", ())


def test_a_done_arriving_while_the_start_answers_busy_goes_on():
    c = Busy()
    q = RunQueue(c, keep_awake=NOAWAKE)
    q.add(sweep(vds=0.1))
    q.add(sweep(vds=0.2))
    q.run()
    c.trigger = RunState.DONE
    q.run()
    assert len(c.started) == 2 and q.view().on and not q.view().entries


@pytest.mark.parametrize("error", [KeyboardInterrupt(), SystemExit(2)])
def test_whatever_leaves_start_the_queue_is_not_starting_and_holds_refused(error):
    c = FakeControl()
    q = RunQueue(c, keep_awake=NOAWAKE)
    first = q.add(sweep(vds=0.1))
    q.add(sweep(vds=0.2))
    c.raises = error
    with pytest.raises(type(error)):
        q.run()
    view = q.view()
    assert q.starting is False and not view.on
    assert [e.id for e in view.entries][0] == first.id and len(view.entries) == 2
    assert view.held[0] == "refused"
    assert type(error).__name__ in view.held[1][1][""][1][0]
    assert view.position is None
    c.raises = None
    q.proceed()
    assert c.started[0].values["vds"] == 0.1 and q.view().on


def test_a_stop_during_starting_holds_stopped_not_refused():
    c = FakeControl()
    q = RunQueue(c, keep_awake=NOAWAKE)
    q.add(sweep())
    q.add(sweep(vds=0.2))
    c.raises = StoppedBeforeStart("Stopped before the run started.")
    q.run()
    view = q.view()
    assert view.held == ("stopped", ()) and not view.on and len(view.entries) == 2
    assert view.position is None


def test_a_closed_queue_ignores_the_late_answer_of_its_start():
    c = FakeControl()
    q = RunQueue(c, keep_awake=NOAWAKE)
    q.add(sweep())
    c.hold_start, c.raises = threading.Event(), RuntimeError("boom")
    thread = threading.Thread(target=q.run)
    thread.start()
    assert c.in_start.wait(WAIT)
    q.close()
    c.hold_start.set()
    thread.join(WAIT)
    view = q.view()
    assert view.entries == () and view.held is None and not view.on


def test_a_closed_queue_starts_nothing_for_a_late_ending():
    c = FakeControl()
    q = RunQueue(c, keep_awake=NOAWAKE)
    q.add(sweep())
    q.add(sweep(vds=0.2))
    q.run()
    listeners = list(c.listeners)
    q.close()
    for listener in listeners:
        listener(ended())
    assert len(c.started) == 1 and q.view().held is None


# queue on a real control ------------------------------------------------------------


def wait_stopped(b):
    b.rc.stop()
    assert b.rc.wait(WAIT) is not None


def test_a_second_run_call_in_the_gap_after_a_stop_starts_nothing(control):
    b = control()
    inside, release = threading.Event(), threading.Event()

    def gap(result):  # first listener: the gap before the queue's own
        inside.set()
        assert release.wait(WAIT)

    b.rc.on_ended(gap)
    queue = RunQueue(b.rc, keep_awake=NOAWAKE)
    queue.add(endless())
    queue.add(endless())
    queue.run()
    until(lambda: b.rc.view().state == "running", "the run to go")
    assert b.rc.stop()
    assert inside.wait(WAIT)
    queue.run()  # a double click, in the gap
    queue.proceed()
    assert len(b.spy.loans) == 1 and len(queue.view().entries) == 1
    release.set()
    until(lambda: queue.view().held is not None, "the hold")
    assert queue.view().held == ("stopped", ()) and not queue.view().on
    assert len(b.spy.loans) == 1


def test_a_run_call_while_a_start_that_fails_before_the_loan_is_in_flight_is_not_stuck(
    control,
):
    b = control()
    inside, release = threading.Event(), threading.Event()

    def lend(roles, **kwargs):
        inside.set()
        assert release.wait(WAIT)
        raise BenchRefused("busy", "x")

    b.spy.lend = lend
    queue = RunQueue(b.rc, keep_awake=NOAWAKE)
    queue.add(tagged())
    thread = threading.Thread(
        target=lambda: pytest.raises(RunRefused, b.rc.start, tagged())
    )
    thread.start()
    assert inside.wait(WAIT)
    queue.run()
    assert queue.view().on and queue.view().held is None  # waits for the ending
    release.set()
    thread.join(WAIT)
    until(lambda: queue.view().held is not None, "the queue to hold, not to hang on")
    assert not queue.view().on and queue.view().held[0] == "failed"
    assert len(queue.view().entries) == 1


def test_a_bench_lent_to_someone_else_holds_the_queue_refused(control):
    b = control()
    foreign = b.rig.live.lend(["gate", "drain"])
    try:
        queue = RunQueue(b.rc, keep_awake=NOAWAKE)
        queue.add(tagged())
        queue.run()
        view = queue.view()
        assert not view.on and view.held[0] == "refused"
        assert len(view.entries) == 1
    finally:
        foreign.give_back(None)


# a run that begun never ends as "nothing began" -------------------------------------------


@pytest.mark.parametrize("how", ["raises", "none"])
def test_a_run_with_no_result_ends_failed_and_not_safe_and_names_every_instrument(
    control, monkeypatch, how
):
    b = control()
    real = Runner.wait

    def wait(self, timeout=None):
        if timeout is None:
            if how == "raises":
                raise RuntimeError("the result is lost")
            return None
        return real(self, timeout)

    monkeypatch.setattr(Runner, "wait", wait)
    told = []
    b.rc.on_ended(told.append)
    b.rc.start(tagged())
    until(lambda: told, "the ending")
    until(lambda: not b.rc.view().busy, "the ending to be over")
    view = b.rc.view()
    assert (view.state, view.safe) == ("failed", False)
    assert view.not_safe and view.error
    names = tuple(sorted(b.spy.loans[0].bench.instruments))
    assert names and b.spy.kwargs == [{"not_safe_unknown": names}]
    assert b.spy.given == [None]
    until(lambda: not b.rig.view().lent, "the loan to end")
    assert b.rig.view().zero.not_safe  # the bench does not believe them at zero


# abandon ----------------------------------------------------------------------------


class Hang:
    def __init__(self):
        self.inside, self.release = threading.Event(), threading.Event()


def hang_start(monkeypatch, where, hang):
    if where == "init":
        real = Runner.__init__

        def init(self, *args, **kwargs):
            hang.inside.set()
            assert hang.release.wait(WAIT)
            real(self, *args, **kwargs)

        monkeypatch.setattr(Runner, "__init__", init)
    else:
        real = Runner._connect_used

        def connect(self, used):
            hang.inside.set()
            assert hang.release.wait(WAIT)
            return real(self, used)

        monkeypatch.setattr(Runner, "_connect_used", connect)


def start_in_thread(b, request, out):
    def go():
        try:
            out.append(("ok", b.rc.start(request)))
        except BaseException as error:  # noqa: BLE001
            out.append(("error", error))

    thread = threading.Thread(target=go)
    thread.start()
    return thread


def holds_balance(b):
    holds = b.awake.holds
    return len(holds) >= 1 and all(h.released == 1 for h in holds)


@pytest.mark.parametrize("where", ["init", "connect"])
def test_abandon_during_the_start_stops_it_before_anything_begins(
    control, monkeypatch, where
):
    b = control()
    hang = Hang()
    hang_start(monkeypatch, where, hang)
    out = []
    thread = start_in_thread(b, endless(), out)
    assert hang.inside.wait(WAIT)
    answers = []
    abandoner = threading.Thread(target=lambda: answers.append(b.rc.abandon("stuck")))
    abandoner.start()
    if where == "init":
        until(lambda: b.rc._actor.snapshot().slot.stop_early, "the Stop to be asked")
    else:
        until(lambda: b.rc._go.runner._stop_early, "the runner to remember the Stop")
    hang.release.set()
    thread.join(WAIT)
    abandoner.join(WAIT)
    assert len(out) == 1 and out[0][0] == "error"
    assert isinstance(out[0][1], StoppedBeforeStart)
    assert answers == [True]
    assert b.spy.given == [None]
    assert not b.rig.view().lent
    assert support.filemeter.voltages(b.tmp_path / "m") == []  # nothing ran
    assert holds_balance(b)
    assert len(b.closed) == 1


def test_abandon_does_not_trust_none_alive_while_a_start_is_under_way(
    control, monkeypatch
):
    b = control()
    monkeypatch.setattr(runcontrol, "_ABANDON_START_WAIT", 0.3, raising=False)
    hang = Hang()
    hang_start(monkeypatch, "connect", hang)
    out = []
    thread = start_in_thread(b, endless(), out)
    assert hang.inside.wait(WAIT)
    assert b.rc.abandon("stuck") is False
    assert b.spy.reclaims == [] and b.rig.view().lent and b.rc.view().busy
    hang.release.set()  # the start finds the Stop that abandon left, and ends
    thread.join(WAIT)
    assert out and isinstance(out[0][1], StoppedBeforeStart)
    b.settled()
    assert b.rc.abandon("again") is True and holds_balance(b)


def test_abandon_calls_the_ending_listeners_and_a_queue_on_holds_not_safe(
    control, monkeypatch
):
    b = control()
    told, busy = [], []

    def listener(result):
        busy.append(b.rc.view().busy)
        told.append(result)

    b.rc.on_ended(listener)
    queue = RunQueue(b.rc, keep_awake=NOAWAKE)
    queue.add(Request(ref("ignores_stop"), {}))
    queue.add(Request(ref("ignores_stop"), {}))
    b.rc._settings = RunSettings(env=support.ENV, stop_grace=60.0)
    release, real = threading.Event(), Runner._ask_safe

    def ask_safe(self, run, name):
        assert release.wait(WAIT)
        return real(self, run, name)

    monkeypatch.setattr(Runner, "_ask_safe", ask_safe)
    queue.run()
    b.wait_view(lambda v: v.points >= 1, "the first point")
    assert b.rc.abandon("The run would not end.") is True
    assert len(told) == 1 and busy == [False]
    assert told[0].safe is False and told[0].state is RunState.FAILED
    assert told[0].not_safe
    view = queue.view()
    assert view.held is not None and view.held[0] == "not-safe" and not view.on
    assert len(view.entries) == 1
    release.set()
    b.rc.close(WAIT)
    assert len(told) == 1  # the run's own ending finds nothing left to say


def test_abandon_marks_not_safe_only_when_the_reclaim_took_the_loan(
    control, monkeypatch
):
    b = control()
    monkeypatch.setattr(runcontrol, "_ABANDON_WAIT", 0.3)
    stuck, real = threading.Event(), Runner.close

    def close(runner):
        assert stuck.wait(WAIT)
        real(runner)

    monkeypatch.setattr(Runner, "close", close)
    b.rc.start(tagged())
    until(lambda: b.spy.given, "the loan to be given back")
    assert b.rc.view().busy  # the loan is back, the runner is not closed yet
    assert b.rc.abandon("late") is True
    view = b.rc.view()
    assert view.state == "done" and view.safe is True  # the run's own result stands
    stuck.set()


# the loan's run, from the control -----------------------------------------------------


def test_the_control_names_its_run_to_the_loan_and_a_forged_run_shows_nothing(control):
    b = control()
    seen = []
    real = b.spy.lend

    def lend(roles, **kwargs):
        loan = real(roles, **kwargs)
        return dataclasses.replace(
            loan, expect=lambda run: (seen.append(run), loan.expect(run))
        )

    b.spy.lend = lend
    run = b.rc.start(endless())
    assert set(seen) == {run}
    lend_review.tell(
        b.rig, lend_review.notice(run="forged", set={"voltage": 9.0}), name="m"
    )
    assert b.rig.role("gate").output != 9.0
    wait_stopped(b)
    b.settled()


# notes and once-per-run logs -----------------------------------------------------------


def test_a_window_that_raises_is_logged_once_per_run_not_once_per_control(
    control, caplog
):
    b = control()

    def boom():
        raise RuntimeError("window bug")

    b.rc._on_change = boom
    with caplog.at_level(logging.WARNING, logger="nanoapp.core.runcontrol"):
        for _ in range(2):
            caplog.clear()
            b.rc.start(tagged())
            assert b.rc.wait(WAIT) is not None
            until(lambda: not b.rc.view().busy, "the ending")
            assert [r for r in caplog.records if "on_change" in r.getMessage()]


def test_a_loan_that_could_not_be_given_back_reaches_the_view(control):
    b = control()
    real = b.spy.lend

    def lend(roles, **kwargs):
        loan = real(roles, **kwargs)

        def give_back(result=None, **more):
            loan.give_back(result, **more)
            raise RuntimeError("disk full")

        return dataclasses.replace(loan, give_back=give_back)

    b.spy.lend = lend
    b.rc.start(tagged())
    assert b.rc.wait(WAIT) is not None
    until(lambda: not b.rc.view().busy, "the ending")
    assert [p for p in b.rc.view().export_problems if "given back" in p]


def test_two_quick_notes_after_a_run_end_with_the_newer_text_on_disk(
    control, monkeypatch
):
    b = control()
    b.rc.start(tagged())
    b.settled()
    entered, gate, writes = threading.Event(), threading.Event(), []
    real = runcontrol.datafolder.set_notes

    def set_notes(folder, notes):
        if notes == "one":
            entered.set()
            assert gate.wait(WAIT)
        real(folder, notes)
        writes.append(notes)

    monkeypatch.setattr(runcontrol.datafolder, "set_notes", set_notes)
    b.rc.set_notes("one")
    assert entered.wait(WAIT)
    b.rc.set_notes("two")
    gate.set()
    b.rc._io.call(lambda: None)  # the notes lane has written what it was handed
    assert writes[-1] == "two" and b.rc.view().request.notes == "two"
