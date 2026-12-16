"""What the tests of an early stop share: a watch on the calls an instrument gets in a run's life, a Ctrl+C raised on purpose, and a set of instruments with two meters."""

import threading
import time
from nanoapp_core.actor import Actor
from core_support import filemeter
from core_support.runner import SLOW, WAIT, alive, instruments_data


def wait_for_voltage(directory):
    """Wait until the experiment has put a voltage other than zero on the meter."""
    deadline = time.monotonic() + WAIT
    while not any(volts for _, volts in filemeter.voltages(directory)):
        assert time.monotonic() < deadline, "the experiment set no voltage"
        time.sleep(0.01)


LIFE = ("run.begin", "safe", "run.end")


def watch(runner, before=None, after=None):
    """Record every (instrument, method) of an instrument's run's life; `before(name,
    method)` and `after(name, method)` may raise (a Ctrl+C, an error) around the real call."""
    calls = []
    real = runner._instruments.request

    def request(name, method, /, **params):
        if method in LIFE:
            calls.append((name, method))
        if before is not None:
            before(name, method)
        reply = real(name, method, **params)
        if after is not None:
            after(name, method)
        return reply

    runner._instruments.request = request
    return calls


def once(function):
    """Call `function` the first time only, and only on the main thread (where Ctrl+C lands)."""
    done = []

    def run(*args, **kwargs):
        if not done and threading.current_thread() is threading.main_thread():
            done.append(1)
            function()

    return run


def assert_no_experiment(rig):
    """The experiment's process is gone (the drivers' stay: the instruments stay connected)."""
    deadline = time.monotonic() + WAIT
    while any(alive(pid) for pid in rig.experiment_pids()):
        assert time.monotonic() < deadline, "the experiment's process still runs"
        time.sleep(0.02)


def raise_ctrl_c():
    raise KeyboardInterrupt


def patch_send(monkeypatch, kind, before=None, after=None):
    """Run `before` / `after` around the sending of an event of class `kind` to a runner's actor
    (the seam where the run's state machine was once patched)."""
    real = Actor.send

    def send(self, event):
        mine = isinstance(event, kind)
        if mine and before is not None:
            before(self, event)
        real(self, event)
        if mine and after is not None:
            after(self, event)

    monkeypatch.setattr(Actor, "send", send)


TWO = {"gate": "m:a", "drain": "n:a", "inst": "m"}


def two(make, tmp_path):
    data = instruments_data(
        tmp_path,
        limits=SLOW,
        roles=TWO,
        extra={
            "n": {
                "plugin": "file-source-meter",
                "address": str(tmp_path / "n"),
                "connect_timeout": 30,  # a slow runner is not a lost instrument
                "check_every": 0,
                "limits": SLOW,
            }
        },
    )
    return make(data)
