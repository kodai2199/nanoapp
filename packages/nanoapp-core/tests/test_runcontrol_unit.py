"""The parts of the run control that need no worker: the guard (keep awake, sleep check),
the progress rate, the words for a duration, and the pace of `on_change`."""

import threading
import time

import pytest

from nanoapp_core import runcontrol
from nanoapp_core.runcontrol import Guard, RunControl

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


# 3. the pace of on_change


def test_on_change_for_progress_is_at_most_about_ten_a_second_and_the_last_one_comes():
    told = []
    cond = threading.Condition()

    def on_change():
        with cond:
            told.append(time.monotonic())
            cond.notify_all()

    control = RunControl(
        object(), [], save=None, exports=lambda: [], on_change=on_change
    )
    for _ in range(500):
        control._changed(soft=True)
    with cond:
        assert cond.wait_for(lambda: len(told) >= 2, WAIT)  # the trailing one
    time.sleep(0.25)
    assert 2 <= len(told) <= 4  # one at once, one trailing, never one per call
    control._changed()  # a state change is never held back
    assert len(told) >= 3
    control.close()
