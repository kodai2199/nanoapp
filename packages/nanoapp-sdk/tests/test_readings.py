"""M6 (SDK 0.5.0): what a driver's worker notes of a run and sends as ``run.readings``.

The unit tests drive ``_Readings`` with a fake clock and a recording ``notify``; the
worker tests play the app core over the pipes, as ``test_worker.py`` does. Every wait is
on an event or a queue; the only sleeps are the ones where the assertion is that nothing
more arrives.
"""

import queue
import time
from types import SimpleNamespace

import pytest

from nanoapp_sdk import roles
from nanoapp_sdk._engine import Link
from nanoapp_sdk._worker import READINGS_EVERY, _NotingLink, _Readings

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
        lambda method, **params: sent.put((method, params)),
        7,
        clock=clock,
        every=every,
        **kwargs,
    )
    return readings, sent, clock


def binding(role=roles.SourceMeter, channel="a", name="gate"):
    return SimpleNamespace(role=role, channel=channel, argument=name, limits={})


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


def noting(readings, name="gate", channel="a", role=roles.SourceMeter, driver=None):
    driver = driver or Dummy()
    bound = binding(role, channel, name)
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
                    "role": "SourceMeter",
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


def test_a_role_without_declared_readings_or_setting_sends_nothing():
    class Plain(roles.Role):
        methods = ("poke",)

    class Dummy2:
        def poke(self, channel):
            return 1.0

    readings, sent, clock = make(every=0.0)
    link, _ = noting(readings, role=Plain, driver=Dummy2())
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
    def broken(method, **params):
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
