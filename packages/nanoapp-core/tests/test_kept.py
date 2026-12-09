"""Kept channels (M6.4 D6, F8, R10): a run may leave a channel kept; the bench remembers it,
refuses a start that leaves it out, lets one that uses it take it over, and gives it back
on a zero or a set by hand. Real workers on file meters; the experiments are in
`plugins/keeps`."""

import dataclasses
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest
from nanoapp_core import bench, errors, experiments
from nanoapp_core.errors import BenchRefused
from nanoapp_core.runner import kept_text
from nanoapp_core.runstate import RunState

_spec = importlib.util.spec_from_file_location(
    "kept_rig", Path(__file__).with_name("kept_rig.py")
)
rig = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rig)
make_rig, token, run = rig.make_rig, rig.token, rig.run
until, exp, BOTH, WAIT = rig.until, rig.exp, rig.BOTH, rig.WAIT
filemeter = rig.filemeter


def kept_gate(make_rig, tmp_path, run, level=0.5):
    """A bench with the gate (m:a) kept at `level` by a finished run."""
    bench = rig.two_rig(make_rig, tmp_path)
    out = run(bench, BOTH, exp("keeps_gate"), {"level": level})
    assert out.result.state is RunState.DONE and out.result.safe
    return bench, out


def blockers_of(view, name):
    found = experiments.offers([rig.support.PLUGINS], view, prepared=lambda _: True)
    (offer,) = [o for o in found if o.ref == exp(name)]
    return offer.blockers


def test_a_keep_ending_leaves_the_channel_kept(make_rig, tmp_path, run):
    bench, out = kept_gate(make_rig, tmp_path, run)
    assert out.result.kept == {"gate": {"value": 0.5, "unit": "V"}}
    assert out.result.started and out.result.started_kept == ()
    assert kept_text("gate", 0.5, "V") == "gate kept on at 0.500 V"
    assert "gate kept on at 0.500 V" in out.logs()
    assert rig.filemeter.last(tmp_path / "m")["a"] == 0.5  # not brought to zero
    assert rig.filemeter.last(tmp_path / "n")["a"] == 0.0  # the drain was
    gate, drain = bench.role("gate"), bench.role("drain")
    assert gate.kept == (0.5, "V") and gate.output == 0.5 and not gate.keep_only
    assert drain.kept is None and drain.output == 0.0
    (kept,) = bench.live.kept()
    assert (kept.instrument, kept.channel, kept.value, kept.unit) == (
        "m",
        "a",
        0.5,
        "V",
    )
    assert kept.role == "gate" and kept.run == out.result.run


def test_a_start_that_leaves_it_out_is_blocked_and_refused(make_rig, tmp_path, run):
    bench, out = kept_gate(make_rig, tmp_path, run)
    blockers = blockers_of(bench.view(), "uses_drain")
    assert errors.Blocker("kept", ("gate", "m:a", 0.5, "V")) in blockers
    for name in ("uses_gate", "keeps_gate"):
        codes = {b.code for b in blockers_of(bench.view(), name)}
        assert not codes & {"kept", "output-not-zero"}, name
    with pytest.raises(BenchRefused) as caught:
        bench.live.lend(["drain"])
    assert caught.value.code == "kept"
    assert caught.value.detail == ("gate", "m:a", 0.5, "V")
    # the runner too: a kept channel none of its roles binds
    refused = run(bench, BOTH, exp("uses_drain"))
    assert refused.refused is not None and "kept" in str(refused.refused)
    assert bench.role("gate").kept == (0.5, "V")
    assert filemeter.last(tmp_path / "m")["a"] == 0.5


def test_a_start_that_uses_it_takes_it_over_and_ends_at_zero(make_rig, tmp_path, run):
    bench, _ = kept_gate(make_rig, tmp_path, run)
    out = run(bench, BOTH, exp("uses_gate"))
    assert out.result.state is RunState.DONE and out.result.safe
    assert out.result.started_kept == ("gate",) and out.result.kept == {}
    assert filemeter.last(tmp_path / "m")["a"] == 0.0
    bench.wait_until(lambda v: bench.role("gate").kept is None, what="the hold to end")
    assert bench.role("gate").output == 0.0 and bench.live.kept() == []


def test_a_run_that_takes_it_over_holds_it_again_only_if_it_says_so(
    make_rig, tmp_path, run
):
    bench, _ = kept_gate(make_rig, tmp_path, run)
    out = run(bench, BOTH, exp("keeps_gate"), {"level": 0.7})
    assert out.result.started_kept == ("gate",)
    assert out.result.kept == {"gate": {"value": 0.7, "unit": "V"}}
    assert bench.role("gate").kept == (0.7, "V")


def test_zero_on_the_bench_walks_a_kept_channel_to_zero_and_clears_it(
    make_rig, tmp_path, run
):
    bench, _ = kept_gate(make_rig, tmp_path, run)
    bench.live.zero()
    bench.wait_until(
        lambda v: v.zero.state == "idle" and bench.role("gate").kept is None,
        what="the zero to end",
    )
    assert filemeter.last(tmp_path / "m")["a"] == 0.0
    assert bench.live.kept() == []


def test_a_failing_zero_walk_keeps_it_kept(make_rig, tmp_path, run):
    bench, _ = kept_gate(make_rig, tmp_path, run)
    filemeter.set_flags(tmp_path / "m", fail=["set_voltage"])
    bench.live.zero()
    view = bench.wait_until(lambda v: v.zero.state == "failed", what="the zero to fail")
    assert [n.role for n in view.zero.not_safe] == ["gate"]
    assert bench.role("gate").kept == (0.5, "V")
    filemeter.set_flags(tmp_path / "m")
    bench.live.zero()
    bench.wait_until(
        lambda v: v.zero.state == "idle" and bench.role("gate").kept is None,
        what="the second zero",
    )


def test_set_by_hand_clears_it(make_rig, tmp_path, run):
    bench, _ = kept_gate(make_rig, tmp_path, run)
    bench.live.set("gate", "0.3")
    # the hold clears at the walk's first real step, so a set that fails keeps it
    bench.wait_until(lambda v: bench.role("gate").walk is None, what="the walk to end")
    assert bench.role("gate").kept is None and bench.live.kept() == []
    assert filemeter.last(tmp_path / "m")["a"] == 0.3


def test_a_kind_that_only_holds_never_blocks(make_rig, tmp_path, run):
    bench = rig.two_rig(make_rig, tmp_path)
    view = bench.view()
    only = dataclasses.replace(
        bench.role("gate"), kept=(1000.0, "Hz"), keep_only=True, output=1000.0
    )
    shown = dataclasses.replace(view, roles=(only, bench.role("drain")))
    codes = {b.code for b in blockers_of(shown, "uses_drain")}
    assert not codes & {"kept", "output-not-zero"}
    codes = {b.code for b in blockers_of(shown, "uses_gate")}
    assert not codes & {"kept", "output-not-zero"}
    # and the same role, a kind that can zero, would block the experiment that leaves it out
    blocking = dataclasses.replace(only, keep_only=False)
    shown = dataclasses.replace(view, roles=(blocking, bench.role("drain")))
    assert "kept" in {b.code for b in blockers_of(shown, "uses_drain")}


def test_when_the_owner_is_killed_a_kept_channel_is_brought_to_zero(tmp_path, token):
    support = rig.support
    cfg, data = tmp_path / "cfg", tmp_path / "data"
    bench.save_instruments(
        cfg / "instruments.toml", {"m1": support.instrument(tmp_path, "m1")}
    )
    bench.save_project(
        data / "bench.toml",
        support.project(gate=("m1:a", support.FULL), drain=("m1:b", support.FULL)),
    )
    owner = subprocess.Popen(
        [
            sys.executable,
            str(Path(__file__).with_name("live_owner_kept.py")),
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
        assert (
            filemeter.last(tmp_path / "m1")["a"] == 0.5
        )  # kept, not zeroed by the run
        support.kill(owner.pid)
        owner.wait(60)
        # the driver's zero walk is slow on a loaded machine: wait on the effect, long
        until(
            lambda: filemeter.last(tmp_path / "m1")["a"] == 0.0,
            "the driver to bring the kept channel to zero",
            timeout=120,
        )
        until(
            lambda: not support.alive(pids[0]),
            "the driver's process to end",
            timeout=120,
        )
    finally:
        owner.kill()
        owner.wait(30)
        owner.stdout.close()
        owner.stderr.close()
