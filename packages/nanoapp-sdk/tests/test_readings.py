"""M6: what a driver's worker notes of a run and sends as ``run.readings``.

The unit tests drive ``_Readings`` with a fake clock and a recording ``notify``; the
worker tests play the app core over the pipes, as ``test_worker.py`` does. Every wait is
on an event or a queue; the only sleeps are the ones where the assertion is that nothing
more arrives.
"""

import io
import queue
import threading
import time
from decimal import Decimal
from types import SimpleNamespace

import pytest

from nanoapp_sdk.wire import Connect, Call, RunBegin, RunEnd, Safe
from nanoapp_sdk import driver, kinds
from nanoapp_sdk.runtime.engine import Link
from nanoapp_sdk.transport.driver_dispatch import (
    READINGS_EVERY,
    _DriverWorker,
    _NotingLink,
    _Readings,
)

WAIT = 5


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def make(every=0.25, **kwargs):
    """A ``_Readings`` that puts what it sends on a queue, and its fake clock."""
    sent = queue.Queue()
    clock = Clock()
    readings = _Readings(
        lambda message: sent.put((message.wire, message.to_json())),
        7,
        clock=clock,
        every=every,
        **kwargs,
    )
    return readings, sent, clock


def binding(kind=kinds.SourceMeter, channel="a", name="gate"):
    return SimpleNamespace(kind=kind, channel=channel, argument=name, limits={})


class Dummy:
    """Links are only asked for ``send``, which calls the driver as the real one does."""

    def __init__(self, fail=None):
        self.fail = fail
        self.calls = []

    def set_voltage(self, channel, volts):
        self.calls.append(("set_voltage", channel, volts))
        if self.fail:
            raise RuntimeError(self.fail)

    def measure_voltage(self, channel):
        self.calls.append(("measure_voltage", channel))
        return 0.25

    def measure_current(self, channel):
        self.calls.append(("measure_current", channel))
        return 1e-9


def noting(readings, name="gate", channel="a", kind=kinds.SourceMeter, driver=None):
    driver = driver or Dummy()
    bound = binding(kind, channel, name)
    bound.driver = driver
    control = SimpleNamespace(sleep=lambda s: None, checkpoint=lambda: None)
    return _NotingLink(bound, control, SimpleNamespace(log=print), readings), driver


def test_the_first_call_is_sent_at_once_and_says_what_was_set_and_read():
    readings, sent, clock = make()
    link, driver = noting(readings)
    link.send("set_voltage", 0.5)
    assert sent.get_nowait() == (
        "run.readings",
        {
            "run": 7,
            "readings": [
                {
                    "kind": "SourceMeter",
                    "channel": "a",
                    "set": {"voltage": 0.5},
                    "read": {},
                    "age": 0.0,
                }
            ],
        },
    )
    assert driver.calls == [("set_voltage", "a", 0.5)]  # only the call itself


def test_within_the_interval_latest_values_win_and_a_timer_flushes_them():
    readings, sent, clock = make(every=0.05)
    link, _ = noting(readings)
    link.send("set_voltage", 0.1)
    sent.get(timeout=WAIT)
    for value in (0.2, 0.3, 0.4):
        link.send("set_voltage", value)
    link.send("measure_current")
    method, params = sent.get(timeout=WAIT)  # the timer, never a busy loop
    (entry,) = params["readings"]
    assert entry["set"] == {"voltage": 0.4}
    assert entry["read"] == {"current": 1e-9}
    assert sent.empty()
    readings.close()


def test_a_notice_carries_only_the_bindings_that_changed():
    readings, sent, clock = make(every=0.0)
    gate, _ = noting(readings, "gate", "a")
    drain, _ = noting(readings, "drain", "b")
    gate.send("set_voltage", 1.0)
    drain.send("measure_voltage")
    gate.send("measure_current")
    seen = [sent.get_nowait()[1]["readings"] for _ in range(3)]
    assert [[e["channel"] for e in notice] for notice in seen] == [["a"], ["b"], ["a"]]
    # the binding keeps its earlier set when it is read again
    assert seen[2][0]["set"] == {"voltage": 1.0}
    assert seen[2][0]["read"] == {"current": 1e-9}
    assert seen[1][0]["set"] == {} and seen[1][0]["read"] == {"voltage": 0.25}


def test_age_is_the_time_since_the_binding_was_last_touched():
    readings, sent, clock = make(every=60)
    gate, _ = noting(readings, "gate", "a")
    drain, _ = noting(readings, "drain", "b")
    gate.send("set_voltage", 1.0)
    sent.get_nowait()
    clock.now += 1.0
    drain.send("set_voltage", 0.5)  # inside the interval: kept
    assert sent.empty()
    clock.now += 2.0
    readings.close()
    (entry,) = sent.get_nowait()[1]["readings"]
    assert entry["channel"] == "b" and entry["age"] == 2.0


def test_close_sends_what_waits_and_then_nothing_more():
    readings, sent, clock = make(every=60)
    link, _ = noting(readings)
    link.send("set_voltage", 0.5)
    sent.get_nowait()
    link.send("set_voltage", 0.0)
    assert sent.empty()  # held back: inside the interval
    clock.now += 1.5
    readings.close()
    (entry,) = sent.get_nowait()[1]["readings"]
    assert entry["set"] == {"voltage": 0.0} and entry["age"] == 1.5
    link.send("set_voltage", 9.0)
    time.sleep(0.05)  # the assertion is that nothing comes
    assert sent.empty()


def test_a_kind_without_declared_readings_or_setting_sends_nothing():
    class Plain(kinds.Kind):
        methods = ("poke",)

    class Dummy2:
        def poke(self, channel):
            return 1.0

    readings, sent, clock = make(every=0.0)
    link, _ = noting(readings, kind=Plain, driver=Dummy2())
    assert link.send("poke") == 1.0
    readings.close()
    time.sleep(0.05)
    assert sent.empty()


def test_a_failed_call_is_not_noted():
    readings, sent, clock = make(every=0.0)
    link, _ = noting(readings, driver=Dummy(fail="boom"))
    with pytest.raises(RuntimeError, match="boom"):
        link.send("set_voltage", 1.0)
    readings.close()
    assert sent.empty()


def test_a_failure_of_the_bookkeeping_never_fails_the_call_and_is_logged_once(capsys):
    def broken(message):
        raise ValueError("cannot send")

    readings = _Readings(broken, 7, every=0.0)
    link, driver = noting(readings)
    assert link.send("measure_voltage") == 0.25
    assert link.send("measure_voltage") == 0.25
    readings.close()
    err = capsys.readouterr().err
    assert err.count("cannot send") >= 1
    assert err.count("not sent") == 1  # said once
    assert len(driver.calls) == 2


def test_the_interval_is_a_quarter_of_a_second_and_the_link_keeps_its_contract():
    assert READINGS_EVERY == 0.25
    assert issubclass(_NotingLink, Link)


class Single:
    """A number that is not an ``int`` or a ``float`` (a numpy float32, say)."""

    def __init__(self, value):
        self.value = value

    def __float__(self):
        return self.value


def test_any_real_number_is_taken_and_comes_out_as_a_plain_number():
    readings, sent, clock = make(every=0.0)
    for value in (Single(0.5), Decimal("0.25"), 3):
        readings.note(binding(), "voltage", "read", value)
    seen = [sent.get_nowait()[1]["readings"][0]["read"]["voltage"] for _ in range(3)]
    assert seen == [0.5, 0.25, 3]
    assert [type(v) for v in seen[:2]] == [float, float]
    assert sent.empty()


@pytest.mark.parametrize(
    "value",
    [
        float("nan"),
        float("inf"),
        float("-inf"),
        Single(float("nan")),
        Decimal("Infinity"),
        True,
        False,
        None,
        "1.5",
        b"1",
        [1.0],
        1j,
        object(),
        pytest.param(10**400, id="huge-int"),
    ],
)
def test_what_is_not_a_finite_real_number_is_left_out(value):
    readings, sent, clock = make(every=0.0)
    readings.note(binding(), "voltage", "read", value)
    readings.close()
    assert sent.empty()


def in_thread(call):
    """Run ``call`` in a thread; the caller learns whether it came back."""
    thread = threading.Thread(target=call, daemon=True)
    thread.start()
    return thread


def blocking_writer():
    """A ``notify`` that records the voltage of what it sends, and waits for ``gate``."""
    sent, entered, gate = [], threading.Event(), threading.Event()

    def notify(message):
        entered.set()
        assert gate.wait(WAIT)
        sent.append(message.readings[0]["set"]["voltage"])

    return notify, sent, entered, gate


def test_a_slow_reader_holds_up_no_other_note_and_nothing_is_lost_or_reordered():
    notify, sent, entered, gate = blocking_writer()
    readings = _Readings(notify, 7, every=0.0)
    gate_link, _ = noting(readings)
    first = in_thread(lambda: gate_link.send("set_voltage", 0.1))
    assert entered.wait(WAIT)  # the first write is now blocked
    others = in_thread(lambda: [gate_link.send("set_voltage", v) for v in (0.2, 0.3)])
    others.join(WAIT)
    assert not others.is_alive()  # both notes came back while the write waits
    assert sent == []
    gate.set()
    first.join(WAIT)
    assert not first.is_alive()
    assert sent == [0.1, 0.2, 0.3]


class FakeTimer:
    """A ``threading.Timer`` that runs only when the test calls ``fn``."""

    made: list

    def __init__(self, delay, fn):
        self.delay, self.fn = delay, fn
        self.daemon = False
        self.started = self.cancelled = False

    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True


def test_a_note_racing_the_timer_is_neither_lost_nor_doubled_nor_out_of_order():
    notify, sent, entered, gate = blocking_writer()
    timers = []

    def fake(delay, fn):
        timers.append(FakeTimer(delay, fn))
        return timers[-1]

    clock = Clock()
    readings = _Readings(notify, 7, clock=clock, every=1.0, timer=fake)
    link, _ = noting(readings)
    gate.set()
    link.send("set_voltage", 0.1)  # at once
    link.send("set_voltage", 0.2)  # inside the interval: the timer is set
    assert len(timers) == 1 and timers[0].started and sent == [0.1]
    gate.clear()
    entered.clear()
    firing = in_thread(timers[0].fn)  # the timer goes off and blocks in the write
    assert entered.wait(WAIT)
    noting_now = in_thread(lambda: link.send("set_voltage", 0.3))  # races it
    noting_now.join(WAIT)
    assert not noting_now.is_alive()
    assert len(timers) == 2  # one timer, set again: not one per note
    gate.set()
    firing.join(WAIT)
    assert not firing.is_alive()
    timers[1].fn()  # the second timer
    assert sent == [0.1, 0.2, 0.3]
    readings.close()
    assert len(timers) == 2


def test_close_leaves_neither_a_timer_nor_a_thread():
    before = threading.active_count()
    readings, sent, clock = make(every=60)
    link, _ = noting(readings)
    link.send("set_voltage", 0.1)
    link.send("set_voltage", 0.2)  # held: a real timer is waiting
    timer = readings._timer
    assert timer is not None
    readings.close()
    assert readings._timer is None
    timer.join(WAIT)
    assert not timer.is_alive()
    assert threading.active_count() == before


@driver(name="Memory", channels=("a",))
class Memory(kinds.SourceMeter):
    def __init__(self):
        self.v = 0.0

    def connect(self, address=None):
        pass

    def set_voltage(self, channel, volts):
        self.v = volts

    def measure_voltage(self, channel):
        return self.v

    def measure_current(self, channel):
        return 0.0


def test_a_failing_flush_at_safe_changes_neither_the_reply_nor_the_results():
    worker = _DriverWorker("m:Memory", Memory, io.BytesIO(), io.BytesIO())
    failing = []

    def notify(message):
        if failing:
            raise ValueError("the notice cannot be written")

    worker.send = notify
    worker._connect(Connect(address="x"))
    bound = {"name": "gate", "channel": "a", "kind": "SourceMeter", "limits": {}}
    worker._begin(RunBegin.from_json({"run": 1, "bindings": [bound]}))
    worker._call(
        Call.from_json(
            {"run": 1, "name": "gate", "method": "set_voltage", "args": [0.5]}
        )
    )
    worker._active.readings._every = 3600  # the walk's notice is held for the flush
    failing.append(True)
    assert worker._safe(Safe.from_json({"run": 1})) == {"results": {"gate": None}}
    worker._end(RunEnd.from_json({"run": 1}))
