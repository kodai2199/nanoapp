"""Dev mode: run an experiment in this process, with no app and no hardware."""

from __future__ import annotations

from nanoapp_sdk.driver import driver
from nanoapp_sdk import roles as _roles
from nanoapp_sdk.manifest import check_plugin

__all__ = ["SimSourceMeter", "check_plugin", "run", "start"]


def run(experiment, *, params=None, roles=None, limits=None, stop_after=None):
    """Run an experiment to its end and return the result.

    The result has ``state`` ("done", "aborted" or "failed"), ``points`` (a list of
    dicts), ``log`` (a list of lines), ``progress`` and, on failure, ``error`` with the
    author's own ``file`` and ``line``.

    ``params`` changes parameters by name. ``roles`` binds instruments:
    ``{"gate": (smu, "a")}``. A role argument left out is bound by default: source-meter
    arguments share one new ``SimSourceMeter``, channel by channel in argument order, and
    a ``roles.Raw`` argument gets that same instrument; any other role, or a third source
    meter, is refused with ``ParameterError`` asking for ``roles``. ``limits`` is passed
    with this run only. ``stop_after=N`` presses Stop after N points.

    Drivers are used as given: ``connect`` and ``disconnect`` are not called.
    """
    raise NotImplementedError


def start(experiment, *, params=None, roles=None, limits=None, stop_after=None):
    """Start an experiment on another thread and return a handle at once.

    ``handle.pause(timeout=None)`` asks for Pause and returns True once the run holds
    (False if it ended or the timeout passed first). ``handle.resume()``,
    ``handle.stop()``. ``handle.wait(timeout=None)`` returns the result, or None if the
    run is not over after ``timeout`` seconds. ``handle.points`` is a copy of the points
    so far.
    """
    raise NotImplementedError


@driver(name="Simulated source meter", channels=("a", "b"))
class SimSourceMeter(_roles.SourceMeter):
    """A two-channel source meter with a made-up transistor: gate on ``a``, drain on ``b``.

    ``SimSourceMeter(seed=0, noise=1e-9)``: the noise on a current reading is repeatable
    from the seed; ``noise=0`` switches it off. ``voltages`` is the present voltage of
    each channel (``{"a": 0.0, "b": 0.0}`` at first) and ``history`` every
    ``(channel, volts)`` it was asked for, in order. The drain current grows with the gate
    voltage above a threshold and with the drain voltage; the gate current is a small
    leak. ``query("*IDN?")`` answers a line starting with ``NanoApp,SimSourceMeter``; any
    other raw command is a ``ValueError``.
    """

    def __init__(self, seed=0, noise=1e-9):
        raise NotImplementedError

    def connect(self, address=None):
        return None

    def set_voltage(self, channel, volts):
        raise NotImplementedError

    def measure_voltage(self, channel):
        raise NotImplementedError

    def measure_current(self, channel):
        raise NotImplementedError

    def write(self, command):
        raise NotImplementedError

    def query(self, command):
        raise NotImplementedError
