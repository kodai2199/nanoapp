"""A crash, in a driver or in the app, still ends with the instruments safe (A8)."""

import importlib.util
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from nanoapp_core.instruments import State
from nanoapp_core.record import JOURNAL
from nanoapp_core.runstate import RunState
from nanoapp_core.errors import Refused
from nanoapp_core.table import open_run

HERE = Path(__file__).resolve().parent
WAIT = 15.0


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helpers = load("test_runner_helpers", HERE / "test_runner.py")
filemeter = helpers.filemeter
alive = helpers.alive
steps_within = helpers.steps_within
exp = helpers.exp
make = helpers.make  # the fixture: a Rig over real workers
SLOW = helpers.SLOW
PLUGINS = helpers.PLUGINS
ZERO = {"a": 0.0, "b": 0.0}
LONG = {"stop": 20, "step": 1}
linux_only = pytest.mark.skipif(sys.platform != "linux", reason="uses os.kill")


def force_kill(pid):
    """Clean-up for a failed test, so a leftover worker does not outlive the suite."""
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, check=False
        )
        return
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def wait_gone(pids, timeout=WAIT):
    deadline = time.monotonic() + timeout
    while any(alive(pid) for pid in pids):
        assert time.monotonic() < deadline, "a worker process still running"
        time.sleep(0.02)


def bench(tmp_path, roles=None, second=False, **instrument):
    """A bench over file meters ``m`` (and ``n``), slow enough to be interrupted."""
    extra = {}
    if second:
        extra["n"] = {
            "plugin": "file-source-meter",
            "address": str(tmp_path / "n"),
            "connect_timeout": 30,  # a slow runner is not a lost instrument
            "check_every": 0,
            "limits": SLOW,
        }
    # Short, so a hung call is found quickly; not so short that a loaded runner misses the
    # restarted driver's first answers (its 'safe') and the test sees a second hang.
    instrument.setdefault("call_timeout", 2.0)
    if second and roles is None:
        roles = {"gate": "m:a", "drain": "m:b", "inst": "n"}
    return helpers.bench_data(
        tmp_path, limits=SLOW, roles=roles, extra=extra, **instrument
    )


def driver_pid(rig, name="m"):
    (pid,) = [p for n, p in rig.pids if n == name and alive(p)]
    return pid


def start_slow(rig, params=LONG):
    run = rig.runner.start(exp("sweep"), params)
    rig.wait_for(lambda events: rig.count_points() >= 1)
    return run


def core_logs(rig):
    return rig.logs("core")


def assert_safe_story(rig, name="m"):
    logs = core_logs(rig)
    assert any(t.startswith(f"{name} stopped answering: ") for t in logs), logs
    assert f"{name} was started again and reconnected" in logs, logs
    assert f"{name} is at its safe state" in logs, logs


# A. the driver's process is killed from outside


@linux_only
def test_a_killed_driver_is_started_again_and_made_safe(make, tmp_path):
    rig = make(bench(tmp_path))
    directory = tmp_path / "m"
    start_slow(rig)
    pids = rig.runner.worker_pids()
    (pid,) = set(pids) - set(rig.experiment_pids())
    os.kill(pid, signal.SIGKILL)
    result = rig.finish()
    assert result.state is RunState.FAILED
    assert result.safe is True and result.not_safe == ()
    final = rig.of_kind("run")[-1]
    assert final.data["safe"] is True and final.data["not_safe"] == []
    assert filemeter.connects(directory) == 2
    assert filemeter.last(directory) == ZERO
    assert steps_within(filemeter.voltages(directory), SLOW["max_step"])
    assert rig.runner.instruments()["m"].state is State.CONNECTED
    assert_safe_story(rig)
    again = rig.run(exp("sweep"), {"stop": 1, "step": 0.5})
    assert again.state is RunState.DONE and again.run != result.run


# B. the driver hangs in a call


def test_a_hung_driver_is_killed_started_again_and_made_safe(make, tmp_path):
    rig = make(bench(tmp_path))
    directory = tmp_path / "m"
    start_slow(rig)
    old = driver_pid(rig)
    filemeter.set_flags(directory, hang=["set_voltage"], only_on_connect=1)
    started = time.monotonic()
    result = rig.finish(WAIT)
    assert time.monotonic() - started < 10
    assert result.state is RunState.FAILED
    assert result.safe is True and result.not_safe == ()
    wait_gone([old])
    assert filemeter.connects(directory) == 2
    assert filemeter.last(directory) == ZERO
    assert rig.runner.instruments()["m"].state is State.CONNECTED
    assert_safe_story(rig)


# C. the driver cannot be started again


@linux_only
def test_a_driver_that_cannot_be_reconnected_is_reported_not_safe(make, tmp_path):
    rig = make(bench(tmp_path, second=True))
    directory = tmp_path / "m"
    directory.mkdir()
    filemeter.set_flags(directory, fail_connect_from=2)
    start_slow(rig)
    os.kill(driver_pid(rig), signal.SIGKILL)
    result = rig.finish()
    assert result.state is RunState.FAILED and result.safe is False
    (entry,) = result.not_safe
    assert entry.startswith("m: could not be brought to its safe state: ")
    assert "connect told to fail" in entry
    final = rig.of_kind("run")[-1]
    assert final.data["safe"] is False and final.data["not_safe"] == [entry]
    assert entry in core_logs(rig)
    assert filemeter.connects(directory) == 1
    assert rig.runner.instruments()["m"].state is State.NOT_REACHABLE
    # the runner and the other instrument go on
    other = rig.run(exp("asks"))
    assert other.state is RunState.DONE and other.safe
    assert rig.runner.instruments()["n"].state is State.CONNECTED


def test_a_hung_driver_that_cannot_be_reconnected_is_reported_not_safe(make, tmp_path):
    rig = make(bench(tmp_path))
    directory = tmp_path / "m"
    directory.mkdir()
    filemeter.set_flags(directory, fail_connect_from=2)
    start_slow(rig)
    filemeter.set_flags(
        directory, hang=["set_voltage"], only_on_connect=1, fail_connect_from=2
    )
    result = rig.finish(WAIT)
    assert result.state is RunState.FAILED and result.safe is False
    assert len(result.not_safe) == 1
    assert "connect told to fail" in result.not_safe[0]
    assert rig.runner.instruments()["m"].state is State.NOT_REACHABLE


# D. two instruments, one lost for good


@linux_only
def test_the_other_instrument_is_made_safe_when_one_is_lost(make, tmp_path):
    roles = {"gate": "m:a", "drain": "n:a", "inst": "m"}
    rig = make(bench(tmp_path, roles=roles, second=True))
    (tmp_path / "m").mkdir()
    filemeter.set_flags(tmp_path / "m", fail_connect_from=2)
    start_slow(rig)
    os.kill(driver_pid(rig, "m"), signal.SIGKILL)
    result = rig.finish()
    assert result.state is RunState.FAILED and result.safe is False
    assert len(result.not_safe) == 1 and result.not_safe[0].startswith("m: ")
    other = tmp_path / "n"
    assert filemeter.voltages(other), "the drain was never set"
    assert filemeter.last(other) == ZERO
    assert steps_within(filemeter.voltages(other), SLOW["max_step"])
    assert rig.runner.instruments()["n"].state is State.CONNECTED


# E. lost during safe itself


def test_a_driver_lost_while_made_safe_is_started_again(make, tmp_path):
    directory = tmp_path / "m"

    def hang_in_safe(event):
        if event.kind == "run" and event.data["state"] == "making safe":
            filemeter.set_flags(directory, hang=["set_voltage"], only_on_connect=1)

    rig = make(bench(tmp_path), hook=hang_in_safe)
    result = rig.run(exp("sweep"), {"stop": 1, "step": 0.5})
    assert filemeter.connects(directory) == 2, "the driver never hung"
    assert (
        result.state is RunState.FAILED
    )  # lost while made safe; its safe state was reached
    assert result.safe is True and result.not_safe == ()
    assert filemeter.last(directory) == ZERO
    assert steps_within(filemeter.voltages(directory), SLOW["max_step"])
    assert_safe_story(rig)


# F. the app itself is killed

HOST = """
import json, sys, threading, time
from pathlib import Path
from nanoapp_core import bench
from nanoapp_core.runner import SaveTo, Runner, RunSettings

data, folders, params, mode, project = (json.loads(a) for a in sys.argv[1:6])
first = threading.Event()
runner = Runner(
    [Path(p) for p in folders],
    bench.parse(data),
    on_event=lambda e: first.set() if e.kind == "points" else None,
    settings=RunSettings(env={"offline": True, "python": sys.executable}),
)
save = SaveTo(Path(project), {"folder": "u", "name": "U"}, "g") if project else None
runner.start("scenarios:scenarios:sweep", params, save=save)
if mode == "finished":
    runner.wait(60)
else:
    first.wait(60)
print(json.dumps(runner.worker_pids()), flush=True)
time.sleep(300)
"""


def start_host(tmp_path, params, mode, project=None):
    host = subprocess.Popen(
        [
            sys.executable,
            "-c",
            HOST,
            json.dumps(bench(tmp_path)),
            json.dumps([str(PLUGINS)]),
            json.dumps(params),
            json.dumps(mode),
            json.dumps(str(project) if project else None),
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    answer = []
    reader = threading.Thread(target=lambda: answer.append(host.stdout.readline()))
    reader.daemon = True
    reader.start()
    reader.join(60)
    if not answer or not answer[0].strip():
        host.kill()
        pytest.fail("the host did not report its workers")
    return host, json.loads(answer[0])


@pytest.fixture
def host_pids():
    pids = []
    hosts = []
    yield hosts, pids
    for host in hosts:
        host.kill()
        host.wait()
        host.stdout.close()
    for pid in pids:
        force_kill(pid)


def test_killing_the_app_during_a_run_leaves_no_worker_and_safe_instruments(
    host_pids, tmp_path
):
    hosts, leftovers = host_pids
    host, pids = start_host(tmp_path, {"stop": 200, "step": 1}, "running")
    hosts.append(host)
    leftovers.extend(pids)
    assert len(pids) == 2 and host.pid not in pids
    assert all(alive(pid) for pid in pids)
    host.kill()
    host.wait()
    wait_gone(pids, 20)
    directory = tmp_path / "m"
    assert filemeter.voltages(directory)
    assert filemeter.last(directory) == ZERO
    assert steps_within(filemeter.voltages(directory), SLOW["max_step"])


def test_a_run_saved_by_the_killed_app_opens_as_interrupted_with_its_points(
    host_pids, tmp_path
):
    hosts, leftovers = host_pids
    project = tmp_path / "data" / "u" / "g"
    host, pids = start_host(tmp_path, {"stop": 200, "step": 1}, "running", project)
    hosts.append(host)
    leftovers.extend(pids)
    (folder,) = [p for p in project.iterdir() if (p / "run.json").is_file()]
    deadline = time.monotonic() + WAIT
    while (
        not (folder / JOURNAL).is_file() or not (folder / JOURNAL).stat().st_size
    ) and time.monotonic() < deadline:
        time.sleep(0.05)  # a point is on disk within about a second of arriving
    host.kill()
    host.wait()
    wait_gone(pids, 20)
    directory = tmp_path / "m"
    assert filemeter.last(directory) == ZERO
    assert steps_within(filemeter.voltages(directory), SLOW["max_step"])
    run = open_run(folder)
    assert run.record["state"] == "interrupted" and run.interrupted_now
    rows = run.table().num_rows
    assert rows >= 1
    assert run.record["points"] == rows
    assert any("interrupted" in line["message"] for line in run.log())
    assert not (folder / JOURNAL).exists()


def test_killing_the_app_with_an_idle_instrument_ends_its_worker(host_pids, tmp_path):
    hosts, leftovers = host_pids
    host, pids = start_host(tmp_path, {"stop": 1, "step": 0.5}, "finished")
    hosts.append(host)
    leftovers.extend(pids)
    assert len(pids) == 1 and host.pid not in pids and alive(pids[0])
    host.kill()
    host.wait()
    wait_gone(pids, 20)
    assert filemeter.last(tmp_path / "m") == ZERO


# G. a role no driver plays


def test_a_role_the_driver_does_not_play_is_refused_before_anything_starts(
    make, tmp_path
):
    roles = {"stage": "m:a"}
    rig = make(bench(tmp_path, roles=roles))
    with pytest.raises(Refused) as caught:
        rig.runner.start(exp("needs_stage"))
    assert "stage" in str(caught.value) and "Thermometer" in str(caught.value)
    assert "file-source-meter" in str(caught.value)
    assert rig.runner.worker_pids() == []
    assert filemeter.connects(tmp_path / "m") == 0
    assert rig.runner.wait(0.1) is None


# H. the workers of the runner


def test_worker_pids_follow_the_workers(make, tmp_path):
    rig = make(bench(tmp_path))
    assert rig.runner.worker_pids() == []
    start_slow(rig)
    during = rig.runner.worker_pids()
    assert len(during) == 2 and len(set(during)) == 2
    assert set(rig.experiment_pids()) <= set(during)
    rig.runner.stop()
    rig.finish()
    assert rig.runner.worker_pids() == [driver_pid(rig)]
    rig.runner.close()
    assert rig.runner.worker_pids() == []
