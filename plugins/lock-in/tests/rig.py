"""Whole runs on the simulators: the simulated SR830 and 34401A (plugins/sim-lock-in) and the
SDK's simulated source meter, each recording what the run asks of it, in order."""

import sys
from pathlib import Path

from nanoapp_sdk import testing

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "sim-lock-in"))

from sim_lock_in import SimLockIn  # noqa: E402

from lock_in.form import LockinMeasurement  # noqa: E402

LOGGED = (
    "set_reference set_input set_filter read_xy overloads state input set_frequency "
    "frequency set_amplitude amplitude set_level level read_voltage configure_voltage "
    "set_voltage measure_voltage measure_current start_meter meter_voltage meter_current "
    "end_meter"
).split()
# Walks and waits take no time: one jump per move.
FAST = {
    "sine": {"max_step": 10.0, "step_delay": 0.0},
    "aux": {"max_step": 100.0, "step_delay": 0.0},
}
G, F0 = 1e-3, 10_000.0  # the simulated SR830's gain and corner frequency


def record(cls):
    """``cls`` with every call of an instrument method put in ``self.calls``."""

    class Recording(cls):
        def __getattribute__(self, name):
            found = super().__getattribute__(name)
            if name not in LOGGED or not callable(found):
                return found
            calls = super().__getattribute__("calls")

            def logged(*args):
                calls.append((name, *args))
                return found(*args)

            return logged

    Recording.__name__ = cls.__name__
    return Recording


class Rig(record(SimLockIn)):
    """The simulated SR830 and 34401A, noiseless; ``calls`` is ``[(method, channel, *args)]``."""

    def __init__(self):
        self.calls = []
        self.input_changes_at = (
            None  # the read_xy after which the front panel is touched
        )
        super().__init__(noise=0)

    def read_xy(self, channel):
        reading = super().read_xy(channel)
        reads = sum(1 for call in self.calls if call[0] == "read_xy")
        if reads == self.input_changes_at:
            self._input = "A"  # someone turned the front panel
        return reading


class Meter(record(testing.SimSourceMeter)):
    def __init__(self):
        self.calls = []
        super().__init__(noise=0)


def expected(f, h, aux=(0.0, 0.0, 0.0, 0.0), sine=0.004):
    """The simulated lock-in's (X, Y, R, phase in degrees) for what it was driven with."""
    import math

    drive = sum(w * v for w, v in zip((1.0, 0.5, 0.25, 0.125), aux)) + sine - 0.004
    r = G * drive / math.sqrt(1 + (f / F0) ** 2) / h
    phase = -math.atan(f / F0)
    return r * math.cos(phase), r * math.sin(phase), r, math.degrees(phase)


def lockin(rig, **settings):
    return (rig, "ref", settings)


def sine(rig, **settings):
    return (rig, "sine", {"settle": 0.0, **settings})


def aux(rig, n=1, **settings):
    return (rig, f"aux{n}", {"settle": 0.0, **settings})


def inner(start, stop, points):
    return {"use": "inner", "start": start, "stop": stop, "points": points}


def outer(start, stop, points):
    return {"use": "outer", "start": start, "stop": stop, "points": points}


def go(roles, params=None, timeout=30, **more):
    """A run to its end on the simulators, ``wait`` 0 unless asked: the result."""
    limits = {**FAST, **more.pop("limits", {})}
    params = {"wait": 0.0, "freq_settle": 0.0, **(params or {})}
    return testing.start(
        LockinMeasurement, params=params, roles=roles, limits=limits, **more
    ).wait(timeout)


def column(result, name):
    return [point[name] for point in result.points]
