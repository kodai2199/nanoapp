"""Setting a voltage by hand, stopping it, outputs to zero, the owner dying, and closing."""

import importlib.util
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from nanoapp_core import bench
from nanoapp_core.errors import BenchRefused
from nanoapp_core.live.views import NotSafe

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
STEP = support.STEP


def refused(call, *args):
    with pytest.raises(BenchRefused) as caught:
        call(*args)
    return caught.value.code, caught.value.detail


def volts(rig, name="m1", channel="a"):
    return [v for c, v in rig.voltages(name) if c == channel]


def bench_on_m1(make_rig, tmp_path, **kwargs):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1")],
        roles=kwargs.pop("roles", project(gate=("m1:a", FULL), drain=("m1:b", FULL))),
        **kwargs,
    ).open()
    rig.connected("m1")
    return rig


def finished(rig, role="gate"):
    return rig.wait_until(
        lambda v: rig.role(role).walk is None, what=f"the walk of {role} to end"
    )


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


def test_from_zero_to_two_volts_in_half_volt_steps_and_nothing_else(make_rig, tmp_path):
    rig = bench_on_m1(make_rig, tmp_path)
    rig.live.set("gate", "2")
    finished(rig)
    assert rig.voltages("m1") == [("a", 0.5), ("a", 1.0), ("a", 1.5), ("a", 2.0)], (
        rig.view().problems
    )
    assert rig.waits.steps == 3  # a delay between steps, none before or after
    assert rig.role("gate").readings[0].value == 2.0  # the reading followed


def test_the_view_shows_the_walk_while_it_goes(make_rig, tmp_path):
    rig = bench_on_m1(make_rig, tmp_path)
    rig.waits.hold(2)
    rig.live.set("gate", "2")
    rig.waits.wait_for_steps(2)
    assert (rig.role("gate").walk.target, rig.role("gate").walk.state) == (
        2.0,
        "walking",
    )
    assert rig.role("drain").walk is None
    rig.waits.release()
    finished(rig)


def test_a_comma_and_a_plus_sign_are_read_like_a_limit(make_rig, tmp_path):
    rig = bench_on_m1(make_rig, tmp_path)
    rig.live.set("gate", "+0,25")
    finished(rig)
    assert rig.voltages("m1") == [("a", 0.25)]


def test_a_voltage_beyond_the_maximum_never_reaches_the_instrument(make_rig, tmp_path):
    rig = bench_on_m1(make_rig, tmp_path)
    assert refused(rig.live.set, "gate", "10.5") == ("beyond-limit", 10.0)
    assert refused(rig.live.set, "gate", "-11") == ("beyond-limit", 10.0)
    assert refused(rig.live.set, "gate", "abc") == ("invalid", "not-a-number")
    assert refused(rig.live.set, "gate", "nan") == ("invalid", "not-finite")
    assert refused(rig.live.set, "gate", "") == ("invalid", "not-a-number")
    assert rig.voltages("m1") == []
    assert rig.role("gate").walk is None


def test_a_new_target_in_the_middle_replaces_the_old_one(make_rig, tmp_path):
    rig = bench_on_m1(make_rig, tmp_path)
    rig.waits.hold(2)
    rig.live.set("gate", "2")
    rig.waits.wait_for_steps(2)
    rig.live.set("gate", "-1")
    assert (rig.role("gate").walk.target, rig.role("gate").walk.state) == (
        -1.0,
        "walking",
    )
    rig.waits.release()
    finished(rig)
    assert volts(rig) == [0.5, 1.0, 0.5, 0.0, -0.5, -1.0]


def test_stop_brings_the_channel_back_to_zero_in_steps(make_rig, tmp_path):
    rig = bench_on_m1(make_rig, tmp_path)
    rig.waits.hold(3)
    rig.live.set("gate", "2")
    rig.waits.wait_for_steps(3)
    rig.live.stop("gate")
    assert (rig.role("gate").walk.target, rig.role("gate").walk.state) == (
        0.0,
        "stopping",
    )
    rig.waits.release()
    finished(rig)
    assert volts(rig) == [0.5, 1.0, 1.5, 1.0, 0.5, 0.0]


def test_stop_without_a_walk_does_nothing(make_rig, tmp_path):
    rig = bench_on_m1(make_rig, tmp_path)
    rig.live.stop("gate")
    assert rig.role("gate").walk is None and rig.voltages("m1") == []
    assert refused(rig.live.stop, "nothing")[0] == "not-found"


def test_without_limits_it_is_refused_and_acceptance_allows_one_jump(
    make_rig, tmp_path
):
    rig = bench_on_m1(
        make_rig, tmp_path, roles=project(gate="m1:a"), warning_seconds=10.0
    )
    role = rig.role("gate")
    assert not role.can_set and role.cannot_set_why == "no-limits"
    assert refused(rig.live.set, "gate", "2") == ("no-limits", "gate")
    assert rig.voltages("m1") == []
    rig.live.warn("gate")
    rig.now = 10.0
    rig.live.accept("gate")
    assert rig.role("gate").can_set
    rig.live.set("gate", "2")
    finished(rig)
    assert rig.voltages("m1") == [("a", 2.0)]  # one jump
    assert rig.waits.steps == 0


def test_an_accepted_role_with_only_a_maximum_still_cannot_go_beyond_it(
    make_rig, tmp_path
):
    rig = bench_on_m1(
        make_rig, tmp_path, roles=project(gate=("m1:a", {"max_voltage": 1.0}))
    )
    rig.live.warn("gate")
    rig.now = 10.0
    rig.live.accept("gate")
    assert refused(rig.live.set, "gate", "2") == ("beyond-limit", 1.0)
    assert rig.voltages("m1") == []


def test_set_says_why_it_cannot(make_rig, tmp_path):
    rig = bench_on_m1(make_rig, tmp_path, roles=project(gate=("m1:a", FULL), inst="m1"))
    assert refused(rig.live.set, "drain", "1") == ("not-bound", "drain")
    assert refused(rig.live.set, "inst", "1")[0] == "no-setting"
    assert refused(rig.live.set, "nothing", "1")[0] == "not-found"
    assert rig.role("drain").cannot_set_why == "not-bound"
    assert rig.role("inst").setting is None
    rig.live.disconnect("m1")
    rig.wait_until(lambda v: rig.instrument_view("m1").state == "not connected")
    assert refused(rig.live.set, "gate", "1") == ("not-connected", "m1")
    assert rig.role("gate").cannot_set_why == "not-connected"


def test_set_and_stop_are_refused_while_zeroing(make_rig, tmp_path):
    rig = bench_on_m1(make_rig, tmp_path)
    rig.live.set("gate", "1")
    finished(rig)
    done = rig.waits.steps
    rig.waits.hold(done + 1)
    rig.live.zero()
    assert rig.view().zero.state == "running"
    rig.waits.wait_for_steps(done + 1)
    assert refused(rig.live.set, "gate", "1") == ("busy", "gate")
    assert refused(rig.live.stop, "gate") == ("busy", "gate")
    role = rig.role("gate")
    assert not role.can_set and role.cannot_set_why == "busy"
    view = rig.view()
    assert ("zeroing", "") in [
        (r.code, r.detail) for r in view.waiting
    ] and not view.ready
    rig.waits.release()
    rig.wait_until(lambda v: v.zero.state == "idle", what="the zero to end")
    assert volts(rig)[-1] == 0.0 and rig.view().zero.not_safe == ()
    rig.live.set("gate", "0.5")  # allowed again
    finished(rig)


def test_zero_walks_every_channel_back_in_steps_and_ends_at_zero(make_rig, tmp_path):
    rig = bench_on_m1(make_rig, tmp_path)
    rig.live.set("gate", "2")
    finished(rig)
    rig.live.set("drain", "1")
    finished(rig, "drain")
    rig.live.zero()
    rig.wait_until(
        lambda v: v.zero.state == "idle" and rig.voltages("m1")[-1][1] == 0.0
    )
    gate = volts(rig)
    assert gate[4:8] == [1.5, 1.0, 0.5, 0.0]
    assert all(abs(a - b) <= 0.5 for a, b in zip(gate, gate[1:]))
    assert volts(rig, channel="b")[-1] == 0.0
    assert rig.view().zero.not_safe == ()
    assert support.filemeter.last(tmp_path / "m1") == {"a": 0.0, "b": 0.0}


def test_zero_with_everything_at_zero_and_with_nothing_connected_is_quiet(
    make_rig, tmp_path
):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1"), instrument(tmp_path, "m2")],
        roles=project(gate=("m1:a", FULL)),
    ).open()
    rig.live.zero()
    rig.wait_until(lambda v: v.zero.state == "idle" and v.zero.not_safe == ())
    rig.connected("m1")
    rig.live.zero()
    rig.wait_until(lambda v: v.zero.state == "idle")
    assert rig.view().zero.not_safe == ()


def test_a_channel_that_cannot_be_made_safe_is_reported_and_the_others_still_go_zero(
    make_rig, tmp_path
):
    rig = make_rig(
        instruments=[instrument(tmp_path, "m1"), instrument(tmp_path, "m2")],
        roles=project(gate=("m1:a", FULL), drain=("m2:a", FULL)),
    ).open()
    rig.connected("m1", "m2")
    rig.live.set("gate", "1")
    rig.live.set("drain", "1")
    finished(rig)
    finished(rig, "drain")
    support.filemeter.set_flags(tmp_path / "m2", fail=["set_voltage"])
    rig.live.zero()
    view = rig.wait_until(lambda v: v.zero.state == "failed", what="the zero to fail")
    assert [(n.role, n.channel) for n in view.zero.not_safe] == [("drain", "m2:a")]
    assert "told to fail" in view.zero.not_safe[0].reason
    assert volts(rig)[-1] == 0.0  # the other one went to zero
    assert support.filemeter.last(tmp_path / "m2")["a"] == 1.0
    support.filemeter.set_flags(tmp_path / "m2")
    rig.live.zero()
    view = rig.wait_until(lambda v: v.zero.state == "idle", what="the second zero")
    assert view.zero.not_safe == ()
    assert support.filemeter.last(tmp_path / "m2")["a"] == 0.0


def test_a_lost_instrument_with_an_output_away_from_zero_is_reported_until_zeroed(
    make_rig, tmp_path
):
    rig = bench_on_m1(make_rig, tmp_path)
    rig.live.set("gate", "1")
    finished(rig)
    (pid,) = rig.live.pids()
    support.kill(pid)
    view = rig.wait_until(
        lambda v: v.zero.not_safe != (), what="the lost channel to be reported"
    )
    assert view.zero.not_safe == (NotSafe("gate", "m1:a", "lost", 1.0),)
    assert view.zero.state == "failed" and not view.ready
    assert ("not-safe", "gate") in [(r.code, r.detail) for r in view.waiting]
    assert rig.role("gate").output == 1.0
    rig.live.zero()  # nothing can be done while it is lost: still reported, nothing stuck
    view = rig.wait_until(lambda v: v.zero.state != "running", what="the zero to end")
    assert view.zero.not_safe[0].role == "gate"
    rig.live.connect("m1")
    rig.connected("m1")
    assert rig.view().zero.not_safe[0].reason == "lost"  # connected is not enough
    rig.live.zero()
    view = rig.wait_until(lambda v: v.zero.state == "idle", what="the zero")
    assert view.zero.not_safe == () and view.ready
    assert rig.role("gate").output == 0.0
    assert volts(rig)[-1] == 0.0


def test_a_lost_instrument_is_returned_by_close(make_rig, tmp_path):
    rig = bench_on_m1(make_rig, tmp_path)
    rig.live.set("gate", "1")
    finished(rig)
    support.kill(rig.live.pids()[0])
    rig.wait_until(lambda v: v.zero.not_safe != ())
    assert rig.close() == (NotSafe("gate", "m1:a", "lost", 1.0),)


def test_a_lost_instrument_that_set_nothing_is_not_reported(make_rig, tmp_path):
    rig = bench_on_m1(make_rig, tmp_path)
    support.kill(rig.live.pids()[0])
    rig.wait_until(lambda v: rig.instrument_view("m1").state == "not responding")
    rig.live.zero()
    view = rig.wait_until(lambda v: v.zero.state == "idle", what="the zero")
    assert view.zero.not_safe == ()


def test_close_brings_the_output_to_zero_first_and_leaves_no_worker(make_rig, tmp_path):
    rig = bench_on_m1(make_rig, tmp_path)
    rig.live.set("gate", "2")
    finished(rig)
    assert rig.close() == ()
    assert volts(rig)[-1] == 0.0
    assert support.filemeter.last(tmp_path / "m1") == {"a": 0.0, "b": 0.0}
    assert rig.live.pids() == []


def test_close_reports_what_it_could_not_make_safe(make_rig, tmp_path):
    rig = bench_on_m1(make_rig, tmp_path)
    rig.live.set("gate", "1")
    finished(rig)
    support.filemeter.set_flags(tmp_path / "m1", fail=["set_voltage"])
    report = rig.close()
    # the driver's own safe word tries every bound channel, the idle one too
    assert [(n.role, n.channel) for n in report] == [
        ("gate", "m1:a"),
        ("drain", "m1:b"),
    ]
    assert all("told to fail" in n.reason for n in report)
    assert rig.close() == report  # the same answer the second time


def test_close_ends_a_walk_in_progress_at_zero(make_rig, tmp_path):
    rig = bench_on_m1(make_rig, tmp_path)
    rig.waits.hold(2)
    rig.live.set("gate", "2")
    rig.waits.wait_for_steps(2)
    rig.waits.release()
    assert rig.close() == ()
    assert support.filemeter.last(tmp_path / "m1")["a"] == 0.0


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
