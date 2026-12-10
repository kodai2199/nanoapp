"""The parts of the run control that need no worker: the guard (keep awake, sleep check),
the progress rate, the words for a duration, and the pace of `on_change`."""

import gc
import json
import threading
import weakref

import pytest

from nanoapp_core import runcontrol
from nanoapp_core.runcontrol import Guard, RunControl
from nanoapp_core.runstate import RunState, RunResult
from nanoapp_core.runner import Event


@pytest.fixture(autouse=True)
def _close_the_controls_actors(monkeypatch):
    """A control made here is never closed: its actor's threads must not outlive the test."""
    made = []
    real = RunControl.__init__

    def init(self, *args, **kwargs):
        real(self, *args, **kwargs)
        made.append(self)

    monkeypatch.setattr(RunControl, "__init__", init)
    yield
    for control in made:
        control._actor.close(2.0)
        control._close_lanes(2.0)


WAIT = 10.0


class Hold:
    def __init__(self):
        self.released = 0

    def release(self):
        self.released += 1


class FakeAwake:
    """Stands in for `awake.keep_awake`: a hold, or a sentence why not."""

    def __init__(self, why=None):
        self.why = why
        self.calls = []
        self.hold = Hold()
        self.on_lost = None

    def __call__(self, reason, *, on_lost=None, **kwargs):
        self.calls.append(reason)
        self.on_lost = on_lost
        if self.why:
            return None, self.why
        return self.hold, None


class Watch:
    """`slept()` answers from a list, then None."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = 0

    def slept(self):
        self.calls += 1
        return self.answers.pop(0) if self.answers else None


class Lines:
    """What the guard warned, with a way to wait for the n-th line."""

    def __init__(self):
        self.lines = []
        self.cond = threading.Condition()

    def __call__(self, text):
        with self.cond:
            self.lines.append(text)
            self.cond.notify_all()

    def wait_for(self, count, timeout=WAIT):
        with self.cond:
            ok = self.cond.wait_for(lambda: len(self.lines) >= count, timeout)
        assert ok, f"only {self.lines} warned"


@pytest.fixture(autouse=True)
def quick_checks(monkeypatch):
    monkeypatch.setattr(runcontrol, "_SLEEP_CHECK", 0.01)


def threads():
    return [t for t in threading.enumerate() if t.name == "run-sleep-watch"]


# 1. the guard


def test_a_guard_holds_the_pc_until_it_is_closed_and_releases_once():
    fake, lines = FakeAwake(), Lines()
    guard = Guard("running", lines, keep_awake=fake, sleep_watch=Watch())
    guard.open()
    assert fake.calls == ["running"] and guard.awake is None and fake.hold.released == 0
    guard.close()
    guard.close()
    assert fake.hold.released == 1 and lines.lines == []
    assert not threads()


def test_a_guard_that_could_not_hold_says_why_once_and_goes_on():
    fake, lines, told = FakeAwake("systemd-inhibit not found"), Lines(), []
    guard = Guard(
        "running",
        lines,
        keep_awake=fake,
        sleep_watch=Watch(),
        changed=lambda: told.append(1),
    )
    guard.open()
    assert guard.awake == "Could not keep this PC awake: systemd-inhibit not found"
    assert lines.lines == [guard.awake]
    guard.close()
    assert fake.hold.released == 0 and lines.lines == [guard.awake]
    assert told  # a window is told


def test_a_hold_that_is_lost_later_is_said():
    fake, lines, told = FakeAwake(), Lines(), []
    guard = Guard(
        "running",
        lines,
        keep_awake=fake,
        sleep_watch=Watch(),
        changed=lambda: told.append(1),
    )
    guard.open()
    fake.on_lost("the helper ended")
    assert "the helper ended" in guard.awake
    assert len(lines.lines) == 1 and "the helper ended" in lines.lines[0]
    assert told
    guard.close()
    fake.on_lost("again, too late")  # after close: nothing more
    assert len(lines.lines) == 1


def test_a_sleep_is_one_warning_line_and_the_thread_ends_with_the_guard():
    lines, watch = Lines(), Watch(None, 720.0)
    guard = Guard("running", lines, keep_awake=FakeAwake(), sleep_watch=watch)
    guard.open()
    lines.wait_for(1)
    assert lines.lines == ["This PC slept for 12 min during this run"]
    guard.close()
    calls = watch.calls
    assert not threads()
    assert watch.calls == calls  # nothing asks after close


def test_a_watch_that_raises_does_not_end_the_check():
    class Bad(Watch):
        def slept(self):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("clock")
            return 3600.0

    lines = Lines()
    guard = Guard("running", lines, keep_awake=FakeAwake(), sleep_watch=Bad())
    guard.open()
    lines.wait_for(1)
    guard.close()
    assert lines.lines == ["This PC slept for 1 h during this run"]


def test_a_guard_is_a_context_manager_and_a_warning_that_raises_is_ignored():
    fake = FakeAwake("no")

    def boom(text):
        raise RuntimeError("stderr closed")

    with Guard("running", boom, keep_awake=fake, sleep_watch=Watch()) as guard:
        assert guard.awake
    assert not threads()


@pytest.mark.parametrize(
    "seconds, words",
    [
        (7.2, "7 s"),
        (59.0, "59 s"),
        (60.0, "1 min"),
        (720.0, "12 min"),
        (3600.0, "1 h"),
        (3600.0 + 25 * 60, "1 h 25 min"),
        (2 * 3600.0, "2 h"),
    ],
)
def test_a_sleep_is_told_in_words(seconds, words):
    assert runcontrol._duration(seconds) == words


# 2. the progress rate


def test_the_remaining_time_comes_from_the_rate_of_the_reports():
    rate = runcontrol._Rate()
    assert rate.remaining() is None
    rate.add(10.0, 2, 10)
    assert rate.remaining() is None  # one report is no rate
    rate.add(10.0, 3, 10)
    assert rate.remaining() is None  # no time passed
    rate.add(14.0, 6, 10)  # 4 done in 4 s
    assert rate.remaining() == pytest.approx(4.0)
    rate.add(16.0, 10, 10)
    assert rate.remaining() == 0.0
    rate.add(17.0, None, None)
    assert rate.remaining() is None  # no total, no estimate


def test_no_progress_in_the_reports_gives_no_estimate():
    rate = runcontrol._Rate()
    rate.add(0.0, 3, 10)
    rate.add(5.0, 3, 10)
    assert rate.remaining() is None


# 3. the pace of on_change, on a clock and timers the test holds


class Timers:
    """Stands in for `threading.Timer`: nothing sleeps, the test fires them."""

    def __init__(self):
        self.made = []

    def __call__(self, delay, call):
        timer = FakeTimer(delay, call)
        self.made.append(timer)
        return timer


class FakeTimer:
    def __init__(self, delay, call):
        self.delay, self.call = delay, call
        self.daemon = False
        self.started = self.cancelled = False

    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True


class Pace:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def delivered(control):
    """The notifier lane has called the window for everything queued so far."""
    control._notifier.call(lambda: None)


def paced():
    told = []
    control = RunControl(
        object(), [], save=None, exports=lambda: [], on_change=lambda: told.append(1)
    )
    control._pace, control._make_timer = Pace(), Timers()
    return control, told


def test_on_change_for_progress_is_at_most_about_ten_a_second_and_the_last_one_comes():
    control, told = paced()
    for _ in range(500):
        control._changed(soft=True)
    delivered(control)
    assert len(told) == 1  # one at once; the rest wait for one trailing call
    (timer,) = control._make_timer.made
    assert timer.started and timer.daemon and timer.delay == pytest.approx(0.1)
    control._pace.now = 0.1
    timer.call()  # the trailing one comes
    delivered(control)
    assert len(told) == 2
    control._changed(soft=True)  # too soon after the trailing one: waits again
    delivered(control)
    assert len(told) == 2 and len(control._make_timer.made) == 2
    control._changed()  # a state change is never held back, and takes the timer's place
    delivered(control)
    assert len(told) == 3 and control._make_timer.made[1].cancelled
    control._pace.now = 5.0
    control._changed(soft=True)
    delivered(control)
    assert len(told) == 4  # after a long quiet: at once


def test_nothing_trails_after_close_says_everything_is_over_or_after_abandon():
    for leave in (lambda c: c.close(), lambda c: c.abandon("x")):
        control, told = paced()
        control._changed(soft=True)
        control._changed(soft=True)
        delivered(control)
        (timer,) = control._make_timer.made
        assert len(told) == 1
        assert leave(control) is True  # no run: nothing to wait for
        assert timer.cancelled
        timer.call()  # a timer that was already firing finds the door shut
        control._changed()
        control._changed(soft=True)
        assert len(told) == 1 and len(control._make_timer.made) == 1


# 4. the remaining time, a pause and a resume


def test_a_pause_is_not_work_for_the_remaining_time():
    rate = runcontrol._Rate()
    rate.add(0.0, 1, 10)
    rate.add(2.0, 2, 10)
    assert rate.remaining() == pytest.approx(16.0)
    rate.pause()
    assert rate.remaining() is None  # nothing is estimated while paused
    rate.add(900.0, 3, 10)  # a report that was already on its way
    rate.resume()
    assert rate.remaining() is None  # until two reports since the resume
    rate.add(1000.0, 3, 10)
    assert rate.remaining() is None
    rate.add(1002.0, 4, 10)
    assert rate.remaining() == pytest.approx(12.0)


def test_the_view_has_no_estimate_while_paused_and_elapsed_keeps_counting():
    now = [100.0]
    control = RunControl(
        object(), [], save=None, exports=lambda: [], clock=lambda: now[0]
    )
    go = runcontrol._Go(runcontrol.Request("x", {}))
    control._go = go
    control._show(go, t0=100.0)

    def tell(kind, **data):
        control._on_event(go, Event(kind, "r", data))

    tell("run", state="running")
    tell("progress", done=1, total=10)
    now[0] = 102.0
    tell("progress", done=2, total=10)
    assert control.view().remaining == pytest.approx(16.0)
    tell("run", state="paused")
    now[0] = 1100.0
    view = control.view()
    assert view.remaining is None and view.state == "paused" and view.elapsed == 1000.0
    tell("run", state="running")
    assert control.view().remaining is None
    tell("progress", done=3, total=10)
    assert control.view().remaining is None
    now[0] = 1102.0
    tell("progress", done=4, total=10)
    assert control.view().remaining == pytest.approx(12.0)


def test_events_after_the_final_state_change_nothing_and_points_come_from_the_record(
    tmp_path,
):
    (tmp_path / "run.json").write_text(json.dumps({"points": 7}), encoding="utf-8")
    control = RunControl(object(), [], save=None, exports=lambda: [])
    go = runcontrol._Go(runcontrol.Request("x", {}))
    control._go = go
    control._show(go)
    heard = []
    control._on_points = lambda run, points: heard.append(len(points))
    result = RunResult("r", RunState.ABORTED, None, None, True, (), tmp_path)

    def tell(kind, **data):
        control._on_event(go, Event(kind, "r", data))

    tell("points", points=[{}, {}, {}])
    assert control.view().points == 3
    control._end(go, result, None)
    view = control.view()
    assert (view.state, view.points, view.busy) == ("aborted", 7, False)
    tell("run", state="making safe", safe=False, not_safe=["x"])
    tell("points", points=[{}, {}])
    tell("progress", done=1, total=2)
    after = control.view()
    assert (after.state, after.points, after.safe, after.done) == (
        "aborted",
        7,
        True,
        None,
    )
    assert heard == [3, 2]  # the window still gets the points; the view does not count


def test_a_second_ending_of_the_same_run_tells_nothing_and_gives_nothing_back(tmp_path):
    control = RunControl(object(), [], save=None, exports=lambda: [])
    go = runcontrol._Go(runcontrol.Request("x", {}))
    control._go = go
    control._show(go)
    given, told = [], []

    class Loan:
        bench = type("B", (), {"instruments": {}})()

        def give_back(self, result=None, **kwargs):
            given.append(result)

    go.loan = Loan()
    control.on_ended(told.append)
    result = RunResult("r", RunState.DONE, None, None, True, (), tmp_path)
    first = threading.Thread(target=control._end, args=(go, result, None))
    first.start()
    first.join()
    # a second ending of the same run (abandon, an abort)
    control._end(go, result, None)
    assert told == [result] and given == [result]


# 5. the chain of runs `_go` keeps


def _chain(control):
    length, go = 0, control._go
    while go is not None:
        length, go = length + 1, go.previous
    return length


def test_a_long_sequence_of_runs_does_not_grow_what_the_control_keeps():
    control = RunControl(object(), [], save=None, exports=lambda: [])
    first = None
    for n in range(200):
        go = runcontrol._Go(runcontrol.Request("x:y", {}), key=n + 1)
        if n % 3:  # one that lent, others that never did
            go.loan = object()
        control._hold_go(go)
        if first is None:
            first = weakref.ref(go)
        if go.loan is not None:
            go.previous = None  # what `_start` does once the loan is out
        assert _chain(control) <= 3
    gc.collect()
    assert first() is None  # the first run is not kept by a chain
    assert _chain(control) <= 3


# 6. the start that holds the slot, and what reads it before it has taken `_go`


def test_a_reader_waits_for_the_start_that_holds_the_slot_to_take_go(monkeypatch):
    control = RunControl(object(), [], save=None, exports=lambda: [])
    in_ask, take, stay = threading.Event(), threading.Event(), threading.Event()
    real_hold, entered = RunControl._hold_go, threading.Event()

    def hold(self, go):
        entered.set()
        assert take.wait(WAIT)  # answered, `_go` not yet taken
        real_hold(self, go)

    def check(self, request, running):
        in_ask.set()
        assert stay.wait(WAIT)  # holds the slot, still checking
        raise runcontrol.RunRefused("no", ())

    monkeypatch.setattr(RunControl, "_hold_go", hold)
    monkeypatch.setattr(RunControl, "_check", check)
    starter = threading.Thread(
        target=lambda: pytest.raises(
            runcontrol.RunRefused, control.start, runcontrol.Request("x:y", {})
        ),
        daemon=True,
    )
    starter.start()
    assert entered.wait(WAIT)
    found: list = []
    reader = threading.Thread(
        target=lambda: found.append(control._holder()), daemon=True
    )
    reader.start()
    reader.join(0.2)
    assert reader.is_alive() and not found  # it waits for the start, it does not guess
    take.set()
    assert in_ask.wait(WAIT)
    reader.join(WAIT)
    holder = control._actor.snapshot().slot.holder
    assert len(found) == 1 and found[0] is control._go and found[0].key == holder
    stay.set()
    starter.join(WAIT)
