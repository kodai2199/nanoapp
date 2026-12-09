"""When the owner dies, pausing for a run, threads that never block, and flooding."""

import importlib.util
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from nanoapp_core import bench, environments
from nanoapp_core.errors import BenchRefused

HERE = Path(__file__).resolve().parent


def _load():
    if "live_support" not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            "live_support", HERE / "live_support.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules["live_support"] = module
        spec.loader.exec_module(module)
    return sys.modules["live_support"]


support = _load()
make_rig = support.make_rig
token = support.token
instrument = support.instrument
project = support.project
FULL = support.FULL
QUICK = 2.0  # a stall is 30 s: a bound far above the normal few ms, far below it


def refused(call, *args):
    with pytest.raises(BenchRefused) as caught:
        call(*args)
    return caught.value.code, caught.value.detail


def bench_threads():
    return {
        t
        for t in threading.enumerate()
        if t.name.startswith(("livebench", "instruments-check", "search-"))
    }


def waits_for(predicate, what, timeout=support.WAIT):
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, f"timed out waiting for {what}"
        time.sleep(0.05)


# the owner dies


def test_when_the_owner_is_killed_each_driver_brings_its_channel_to_zero(
    tmp_path, token
):
    cfg, data = tmp_path / "cfg", tmp_path / "data"
    bench.save_instruments(cfg / "instruments.toml", {"m1": instrument(tmp_path, "m1")})
    bench.save_project(
        data / "bench.toml", project(gate=("m1:a", FULL), drain=("m1:b", FULL))
    )
    owner = subprocess.Popen(
        [
            sys.executable,
            str(HERE / "live_owner.py"),
            str(cfg / "instruments.toml"),
            str(data / "bench.toml"),
            str(support.PLUGINS),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        stdin=subprocess.DEVNULL,
    )
    try:
        line = owner.stdout.readline()
        assert line.startswith("READY"), line + owner.stderr.read()
        pids = [int(p) for p in line.split()[1:]]
        assert len(pids) == 1 and support.alive(pids[0])
        assert support.filemeter.last(tmp_path / "m1")["a"] == 2.0
        support.kill(owner.pid)  # SIGKILL, or TerminateProcess on Windows
        owner.wait(30)
        waits_for(
            lambda: support.filemeter.last(tmp_path / "m1")["a"] == 0.0,
            "the driver to bring the channel to zero",
        )
        waits_for(lambda: not support.alive(pids[0]), "the driver's process to end")
    finally:
        owner.kill()
        owner.wait(30)
        owner.stdout.close()
        owner.stderr.close()
    sent = [v for c, v in support.filemeter.voltages(tmp_path / "m1") if c == "a"]
    assert sent[-1] == 0.0 and 2.0 in sent


# pausing, for the run screen


def test_pause_ends_the_bench_runs_and_resume_begins_them_again(make_rig, tmp_path):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate=("m1:a", FULL), drain=("m1:b", FULL)),
    ).open()
    rig.connected("m1")
    rig.wait_until(lambda v: rig.role("gate").readings[0].value is not None)
    (pid,) = rig.live.pids()
    ended = rig.live.pause_live()
    assert ended.wait(support.WAIT)
    view = rig.view()
    assert view.paused and not view.ready
    assert rig.instrument_view("m1").state == "connected"
    assert rig.live.pids() == [pid]  # connected, the same worker
    assert rig.role("gate").readings[0].value is None  # the readings stopped
    assert refused(rig.live.set, "gate", "1") == ("busy", "gate")
    assert refused(rig.live.zero)[0] == "busy"
    # a run of someone else may begin now: the instrument has no run of ours
    run = [{"name": "gate", "channel": "a", "kind": "SourceMeter", "limits": FULL}]
    instruments = rig.live.instruments
    instruments.request("m1", "run.begin", run="theirs", bindings=run)
    instruments.request("m1", "run.end", run="theirs")
    rig.live.resume_live()
    rig.wait_until(
        lambda v: not v.paused and rig.role("gate").readings[0].value is not None,
        what="the readings to come back",
    )
    assert rig.view().ready
    rig.live.set("gate", "0.5")
    rig.wait_until(lambda v: rig.role("gate").walk is None)
    assert rig.voltages("m1") == [("a", 0.5)]


def test_a_pause_is_refused_while_a_walk_or_a_zero_goes_on_or_a_channel_is_off_zero(
    make_rig, tmp_path
):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate=("m1:a", FULL)),
    ).open()
    rig.connected("m1")
    rig.wait_until(lambda v: rig.role("gate").readings[0].value is not None)
    rig.waits.hold(2)
    rig.live.set("gate", "2")
    rig.waits.wait_for_steps(2)
    assert refused(rig.live.pause_live) == ("busy", "gate")
    rig.waits.release()
    rig.wait_until(lambda v: rig.role("gate").walk is None)
    assert refused(rig.live.pause_live) == ("output-not-zero", ("gate", 2.0))
    assert not rig.view().paused
    rig.waits.hold(rig.waits.steps + 1)
    rig.live.zero()
    rig.waits.wait_for_steps(rig.waits.steps + 1)
    assert refused(rig.live.pause_live) == ("busy", "zeroing")
    rig.waits.release()
    rig.wait_until(lambda v: v.zero.state == "idle", what="the zero to end")
    assert rig.live.pause_live().wait(support.WAIT)  # at zero: allowed
    rig.live.resume_live()
    assert rig.voltages("m1")[-1] == ("a", 0.0)


def test_pause_with_nothing_connected_is_done_at_once(make_rig, tmp_path):
    rig = make_rig(instruments=[instrument(tmp_path, "m1")], roles=project()).open()
    assert rig.live.pause_live().wait(support.WAIT)
    rig.live.resume_live()
    assert not rig.view().paused


# threads that never block


def timed(calls):
    """Run each (name, callable); none may take longer than QUICK."""
    for name, call in calls:
        start = time.monotonic()
        try:
            call()
        except BenchRefused:
            pass
        took = time.monotonic() - start
        assert took < QUICK, f"{name} took {took:.2f} s"


def everything(rig, spare, with_zero=True):
    """Every public action, aimed at instruments that are not the stuck one."""
    live = rig.live
    return [
        ("view", live.view),
        (
            "add_instrument",
            lambda: live.add_instrument(
                f"x{time.monotonic_ns()}", "file-source-meter", "a"
            ),
        ),
        ("set_limit", lambda: live.set_limit("drain", "max_voltage", "5")),
        ("warn", lambda: live.warn("drain")),
        ("cancel_warning", lambda: live.cancel_warning("drain")),
        ("accept", lambda: live.accept("drain")),
        ("bind", lambda: live.bind("inst", spare)),
        ("bind none", lambda: live.bind("inst", None)),
        ("set", lambda: live.set("drain", "1")),
        ("stop", lambda: live.stop("drain")),
        ("search", live.search),
        ("cancel_search", live.cancel_search),
        ("rename", lambda: live.rename_instrument(spare, spare + "x")),
        (
            "set_address",
            lambda: live.set_address(spare + "x", str(rig.tmp_path / "elsewhere")),
        ),
        ("connect all", live.connect),
        ("disconnect spare", lambda: live.disconnect(spare + "x")),
        ("pause", live.pause_live),
        ("resume", live.resume_live),
    ] + ([("zero", live.zero)] if with_zero else [])


def test_nothing_blocks_while_a_driver_never_answers_its_connect(make_rig, tmp_path):
    (tmp_path / "m1").mkdir()
    support.filemeter.set_flags(tmp_path / "m1", hang=["connect"])
    rig = make_rig(
        instruments=[
            instrument(tmp_path, "m1", connect_timeout=30.0),
            instrument(tmp_path, "m2"),
        ],
        roles=project(gate="m1:a", drain=("m2:a", FULL)),
    )
    start = time.monotonic()
    rig.open()
    assert time.monotonic() - start < QUICK
    rig.wait_until(
        lambda v: rig.instrument_view("m1").state == "connecting", what="the connect"
    )
    rig.connected("m2")
    timed(everything(rig, "m2"))
    rig.wait_until(lambda v: v.zero.state == "idle", what="the zero to end")
    start = time.monotonic()
    rig.live.disconnect("m1")  # not refused: nothing is zeroing now
    assert time.monotonic() - start < QUICK
    rig.wait_until(
        lambda v: rig.instrument_view("m1").state == "not connected",
        what="the stuck connect to end when asked",
    )
    start = time.monotonic()
    rig.live.remove_instrument("m1")
    assert time.monotonic() - start < QUICK


def test_nothing_blocks_while_another_instruments_environment_builds(
    make_rig, tmp_path, monkeypatch
):
    real = environments.ensure
    gate, started = threading.Event(), threading.Event()

    def slow(plugin, folder, **kwargs):
        if plugin == "sim-source-meter":
            started.set()
            assert gate.wait(support.WAIT * 2)
        return real(plugin, folder, **kwargs)

    monkeypatch.setattr(
        environments, "is_ready", lambda plugin, folder: plugin != "sim-source-meter"
    )
    monkeypatch.setattr(environments, "ensure", slow)
    sim = bench.Instrument("sim1", "sim-source-meter", "SIM::1", {}, {})
    rig = make_rig(
        instruments=[sim, instrument(tmp_path, "m2")],
        roles=project(gate="sim1:a", drain=("m2:a", FULL)),
        simulated=True,
    ).open()
    rig.wait_until(lambda v: rig.instrument_view("sim1").state == "preparing")
    assert started.wait(support.WAIT)
    rig.connected("m2")
    timed(everything(rig, "m2"))
    assert rig.instrument_view("sim1").state == "preparing"
    gate.set()
    rig.connected("sim1")


def test_nothing_blocks_during_a_long_walk_and_a_stop_ends_it(make_rig, tmp_path):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1"), instrument(tmp_path, "m2")],
        roles=project(gate=("m1:a", {**FULL, "max_step": 0.01}), drain=("m2:a", FULL)),
    ).open()
    rig.connected("m1", "m2")
    rig.waits.hold(5)
    rig.live.set("gate", "9")
    rig.waits.wait_for_steps(5)
    timed(everything(rig, "m2", with_zero=False))
    rig.waits.release()
    rig.live.stop("gate")
    rig.wait_until(lambda v: rig.role("gate").walk is None, what="the stop")
    assert rig.voltages("m1")[-1][1] == 0.0


def test_after_close_no_thread_and_no_worker_of_the_bench_is_left(make_rig, tmp_path):
    before = bench_threads()
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1"), instrument(tmp_path, "m2")],
        roles=project(gate=("m1:a", FULL), drain=("m2:a", FULL)),
    )
    rig.open()
    rig.connected("m1", "m2")
    rig.live.search()
    rig.live.set("gate", "1")
    pids = rig.live.pids()
    assert len(pids) == 2 and bench_threads() - before
    rig.close()
    assert bench_threads() - before == set()
    waits_for(lambda: not any(support.alive(p) for p in pids), "the workers to end")
    assert rig.live.pids() == []


def test_closing_in_the_middle_of_a_search_leaves_no_search_behind(make_rig, tmp_path):
    before = bench_threads()
    rig = make_rig(simulated=True).open()
    rig.live.search()
    assert rig.close() == ()
    assert bench_threads() - before == set()
    assert not rig.view().search.searching


# the notifications


def test_on_change_is_never_called_after_close_returns(make_rig, tmp_path):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=project(gate=("m1:a", FULL)),
        waits=support.Waits(ticks="none"),
    ).open()
    rig.connected("m1")
    rig.close()
    ended = time.monotonic()
    count = len(rig.changes.calls)
    time.sleep(0.4)
    assert len(rig.changes.calls) == count
    assert all(at <= ended for at, _ in rig.changes.calls)


def test_a_flood_of_readings_is_at_most_about_twenty_calls_a_second(make_rig, tmp_path):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1"), instrument(tmp_path, "m2")],
        roles=project(gate=("m1:a", FULL), drain=("m2:a", FULL)),
        waits=support.Waits(ticks="none"),
    ).open()
    rig.connected("m1", "m2")
    rig.wait_until(lambda v: rig.role("gate").readings[0].value is not None)
    start = time.monotonic()
    first = len(rig.changes.calls)
    time.sleep(1.0)
    calls = rig.changes.calls[first:]
    took = time.monotonic() - start
    assert 2 <= len(calls) <= 20 * took + 2, (len(calls), took)
    gaps = [b[0] - a[0] for a, b in zip(calls, calls[1:])]
    assert min(gaps) >= 0.04
    assert any("readings" in parts for _, parts in calls)
    assert all(isinstance(parts, frozenset) for _, parts in calls)
