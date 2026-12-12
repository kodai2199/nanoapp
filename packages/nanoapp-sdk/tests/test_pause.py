"""F5 and the threads behind F4: Pause, Resume and Stop from outside a running experiment.

Every wait in these tests is on a signal. The short timeouts only ever check that
something has *not* happened, so a slow machine cannot make a test fail.
"""

import threading

import pytest

from nanoapp_sdk import Aborted, ParameterError, driver, experiment, kinds, testing
from nanoapp_sdk.runtime import control as _control
from nanoapp_sdk.runtime.control import Control

LONG = 20  # seconds: far more than any step here needs, never waited in full


@driver(name="Gate", channels=("a", "b"))
class Gate(kinds.SourceMeter):
    """Remembers what it is sent, and stops inside ``set_voltage(3.0)`` until the test lets it go."""

    def __init__(self, blocking=True):
        self.volts = {"a": 0.0, "b": 0.0}
        self.sent = []
        self.reached, self.go = threading.Event(), threading.Event()
        if not blocking:
            self.go.set()

    def connect(self, address):
        pass

    def set_voltage(self, channel, volts):
        self.sent.append((channel, volts))
        self.volts[channel] = volts
        if volts == 3.0:
            self.reached.set()
            assert self.go.wait(LONG)

    def measure_voltage(self, channel):
        return self.volts[channel]

    def measure_current(self, channel):
        return 0.0

    def sent_to(self, channel):
        return [volts for name, volts in self.sent if name == channel]


@experiment(name="Staircase", columns={"n": "", "v": "V"})
def staircase(run, out: kinds.SourceMeter):
    for n in range(1, 7):
        out.set_voltage(float(n))
        run.emit(n=n, v=out.measure_voltage())


def paused_at_three():
    """Start the staircase and pause it, just after the driver set 3 V."""
    meter = Gate()
    handle = testing.start(staircase, roles={"out": (meter, "a")})
    assert meter.reached.wait(LONG)
    assert (
        handle.pause(timeout=0) is False
    )  # asked, but the run is still inside the driver
    meter.go.set()
    assert handle.pause(timeout=LONG) is True
    return meter, handle


def test_a_paused_run_makes_no_call_records_no_point_and_keeps_its_outputs():
    meter, handle = paused_at_three()
    sent, points = list(meter.sent), handle.points
    assert points == [{"n": 1, "v": 1.0}, {"n": 2, "v": 2.0}]
    assert handle.wait(timeout=0.2) is None
    assert meter.sent == sent
    assert handle.points == points
    assert meter.volts["a"] == 3.0
    handle.resume()
    result = handle.wait(timeout=LONG)
    assert result.state == "done"
    unpaused = testing.start(
        staircase, roles={"out": (Gate(blocking=False), "a")}
    ).wait()
    assert result.points == unpaused.points
    assert len(result.points) == 6
    assert meter.volts["a"] == 0.0


def test_stop_works_while_paused():
    meter, handle = paused_at_three()
    handle.stop()
    result = handle.wait(timeout=LONG)
    assert result.state == "stopped"
    assert len(result.points) == 2
    assert meter.volts["a"] == 0.0


def test_pause_and_resume_after_the_end_do_nothing():
    handle = testing.start(staircase, roles={"out": (Gate(blocking=False), "a")})
    result = handle.wait(timeout=LONG)
    assert result.state == "done"
    assert handle.pause(timeout=LONG) is False
    handle.resume()
    handle.stop()
    assert handle.wait(timeout=LONG) is result


def test_start_refuses_a_wrong_parameter_on_the_calling_thread():
    with pytest.raises(ParameterError, match="speed"):
        testing.start(
            staircase, roles={"out": (Gate(blocking=False), "a")}, params={"speed": 1}
        )


@experiment(name="Wait", columns={"n": ""})
def wait_a_minute(run):
    run.emit(n=0)
    run.sleep(60)
    run.emit(n=1)


def wait_for(condition):
    done = threading.Event()

    def watch():
        while not condition():
            if done.wait(0.005):
                return
        done.set()

    threading.Thread(target=watch, daemon=True).start()
    assert done.wait(LONG)


def test_pause_stops_the_clock_of_a_wait_and_resume_waits_only_the_rest(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(_control, "monotonic", lambda: now[0])
    handle = testing.start(wait_a_minute)
    wait_for(lambda: len(handle.points) == 1)
    assert handle.pause(timeout=LONG) is True  # nothing of the 60 s has passed yet
    now[0] = 1000.0  # time spent paused does not count
    handle.resume()
    now[0] = 1020.0  # 20 s into the wait ...
    assert handle.pause(timeout=LONG) is True  # ... Pause arrives
    now[0] = 5000.0
    handle.resume()
    now[0] = 5039.0  # 39 of the remaining 40 s
    assert handle.wait(timeout=0.3) is None
    assert handle.points == [{"n": 0}]
    now[0] = 5041.0
    result = handle.wait(timeout=LONG)
    assert result.state == "done"
    assert result.points == [{"n": 0}, {"n": 1}]


def test_stop_cuts_a_wait_short():
    handle = testing.start(wait_a_minute)
    wait_for(lambda: len(handle.points) == 1)
    handle.stop()
    result = handle.wait(timeout=LONG)
    assert result.state == "stopped"
    assert result.points == [{"n": 0}]


def test_stop_acts_in_the_middle_of_a_walk():
    @experiment(name="Far", columns={"v": "V"})
    def far(run, out: kinds.SourceMeter):
        out.set_voltage(50.0)

    meter = Gate()
    handle = testing.start(far, roles={"out": (meter, "a")}, limits={"max_step": 1.0})
    assert meter.reached.wait(LONG)  # the walk is at 3 V, inside the driver
    handle.stop()
    meter.go.set()
    result = handle.wait(timeout=LONG)
    assert result.state == "stopped"
    assert max(meter.sent_to("a")) == 3.0  # the walk went no further
    assert meter.sent_to("a")[-4:] == [3.0, 2.0, 1.0, 0.0]  # and came back in steps


def test_the_control_alone():
    control = Control()
    control.checkpoint()
    control.sleep(0)
    with pytest.raises(ValueError):
        control.sleep(-1)
    control.request_stop()
    assert control.stop_requested is True
    with pytest.raises(Aborted):
        control.checkpoint()
    with pytest.raises(Aborted):
        control.sleep(60)
    control.disarm()
    control.checkpoint()
    control.sleep(0)
    control.finish()
    assert control.wait_until_paused(timeout=LONG) is False
