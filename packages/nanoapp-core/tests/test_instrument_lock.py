"""One worker at a time per instrument address, across processes (M10, J2).

Two workers on one instrument make its output jump, so these run real workers.
"""

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest
from nanoapp_core import instrument_files, instruments, plugins
from nanoapp_core.instruments import InstrumentLost, Instruments, State
from nanoapp_sdk.wire import lock_file, unlock

from core_support import filemeter
from core_support.crashes import force_kill
from core_support.runner import alive

PLUGINS = Path(__file__).resolve().parent / "plugins"
ENV = {"offline": True, "python": sys.executable}


def spec(address, plugin="file-source-meter", **extra):
    # a connect timeout shorter than the wait for the lock: the refusal must still arrive
    return {"plugin": plugin, "address": str(address), "connect_timeout": 2, **extra}


@pytest.fixture
def make():
    made = []

    def build(**items):
        one = Instruments(
            instrument_files.parse({"instruments": items}),
            plugins.find([PLUGINS]),
            env=ENV,
        )
        made.append(one)
        return one

    yield build
    for one in made:
        one.close()


def connected(one, name="m"):
    status = one.connect(name)
    assert status.state is State.CONNECTED, status
    return status


def refused(status, code="instrument-in-use"):
    assert status.state is State.NOT_REACHABLE, status
    assert status.reason.code == code, status.reason


def test_a_second_app_is_refused_until_the_first_has_ended(make, tmp_path):
    first = make(m=spec(tmp_path / "m"))
    second = make(m=spec(tmp_path / "m"))
    connected(first)
    refused(second.connect("m"))
    assert filemeter.connects(tmp_path / "m") == 1  # the driver never touched it
    first.close()
    connected(second)


def test_another_data_home_takes_the_same_lock(make, tmp_path, monkeypatch):
    connected(make(m=spec(tmp_path / "m")))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))  # a snap's terminal
    refused(make(m=spec(tmp_path / "m")).connect("m"))


def test_one_address_under_two_names_is_refused_the_second_time(make, tmp_path):
    address = tmp_path / "Meter"
    one = make(a=spec(address), b=spec(f"  {str(address).upper()} "))
    connected(one, "a")
    status = one.connect("b")
    refused(status, "address-held")
    assert status.reason.facts == {"name": "a"}
    one.disconnect("a")
    refused(one.connect("b"), "driver-said")  # reached: this path is only a spelling


def test_an_instrument_that_was_lost_is_not_named_as_the_holder(make, tmp_path):
    address = tmp_path / "m"
    one = make(a=spec(address, check_every=0), b=spec(address))
    connected(one, "a")
    force_kill(one.pids()[0])
    with pytest.raises(InstrumentLost):
        one.request("a", "identify")
    fd = None
    while fd is None:  # the killed worker lets go as it dies
        fd = lock_file(Path(instruments._lock_of(str(address))))
    try:  # another process has the address now
        refused(one.connect("b"))
    finally:
        unlock(fd)


def test_closing_and_opening_again_never_finds_itself_in_use(make, tmp_path):
    one = make(m=spec(tmp_path / "m"))
    for _ in range(20):
        connected(one)
        again = one.reconnect("m")
        assert again.state is State.CONNECTED, again
        one.disconnect("m")
    for _ in range(20):  # a Refresh of the instruments: closed, then made anew
        fresh = make(m=spec(tmp_path / "m"))
        connected(fresh)
        fresh.close()


def test_a_killed_worker_frees_the_instrument_at_once(make, tmp_path):
    first = make(m=spec(tmp_path / "m", check_every=0))
    second = make(m=spec(tmp_path / "m"))
    connected(first)
    force_kill(first.pids()[0])
    connected(second)


def test_a_simulated_instrument_takes_no_lock(make, tmp_path):
    for one in (
        make(m=spec(tmp_path, "kindprobe")),
        make(m=spec(tmp_path, "kindprobe")),
    ):
        connected(one)


def test_no_lock_folder_no_connect(make, tmp_path, monkeypatch):
    (tmp_path / "file").write_text("")
    monkeypatch.setattr(
        instruments, "locks_folder", lambda: tmp_path / "file" / "locks"
    )
    refused(make(m=spec(tmp_path / "m")).connect("m"), "instrument-lock")
    assert filemeter.connects(tmp_path / "m") == 0


# The app dies while its worker holds an output at 2 V: the worker walks it down.

STEP, DELAY, LEVEL = 0.1, 0.7, 2.0  # down in 14 s: a slow start is still refused

HOST = """
import json, sys, time
from nanoapp_core import instrument_files, plugins
from nanoapp_core.instruments import Instruments

data, folder, limits, level = (json.loads(a) for a in sys.argv[1:5])
one = Instruments(
    instrument_files.parse(data),
    plugins.find([folder]),
    env={"offline": True, "python": sys.executable},
)
one.connect("m")
bound = {"name": "out", "channel": "a", "kind": "SourceMeter", "limits": limits}
one.request("m", "run.begin", run="r", bindings=[bound])
one.request("m", "call", run="r", name="out", method="set_voltage", args=[level], timeout=60)
print(json.dumps(one.pids()), flush=True)
time.sleep(300)
"""


def test_a_new_app_waits_out_the_walk_of_a_killed_one(make, tmp_path):
    address = tmp_path / "m"
    data = {"instruments": {"m": spec(address)}}
    limits = {"max_step": STEP, "step_delay": DELAY, "max_voltage": 5.0}
    host = subprocess.Popen(
        [sys.executable, "-c", HOST]
        + [json.dumps(a) for a in (data, str(PLUGINS), limits, LEVEL)],
        stdout=subprocess.PIPE,
        text=True,
    )
    pids = []
    try:
        pids = json.loads(host.stdout.readline())
        host.kill()
        host.wait()
        second = make(m=spec(address))
        refused(second.connect("m"))
        assert filemeter.last(address)["a"] > 0  # refused while still walking
        assert filemeter.connects(address) == 1
        deadline = time.monotonic() + 60
        while any(alive(pid) for pid in pids):  # no event: it is not our child
            assert time.monotonic() < deadline, "the walk never ended"
            time.sleep(0.1)
        connected(second)
        levels = [0.0] + [volts for _, volts in filemeter.voltages(address)]
        steps = [abs(b - a) for a, b in zip(levels, levels[1:])]
        assert max(steps) <= STEP + 1e-9, levels
        assert max(levels) == LEVEL and levels[-1] == 0.0
    finally:
        host.kill()
        host.wait()
        host.stdout.close()
        for pid in pids:
            force_kill(pid)
