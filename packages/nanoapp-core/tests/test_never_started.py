"""A run whose experiment never started (M6.4 R10): no `safe` call, no zero line, a channel
held before it stays held, and a start the worker refused carries its problems."""

import importlib.util
from pathlib import Path

from nanoapp_core.runstate import RunState

_spec = importlib.util.spec_from_file_location(
    "held_rig", Path(__file__).with_name("held_rig.py")
)
rig = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rig)
make_rig, token, run, requests = rig.make_rig, rig.token, rig.run, rig.requests
exp, BOTH, filemeter = rig.exp, rig.BOTH, rig.filemeter


def held_bench(make_rig, tmp_path, run):
    bench = rig.two_rig(make_rig, tmp_path)
    run(bench, BOTH, exp("holds_gate"), {"level": 0.5})
    assert bench.role("gate").held == (0.5, "V")
    return bench


def safe_calls(requests, start):
    return [n for n, m in requests[start:] if m == "safe"]


def test_a_start_the_worker_refuses_with_problems_makes_nothing_safe(
    make_rig, tmp_path, run, requests
):
    bench = held_bench(make_rig, tmp_path, run)
    first = len(requests)
    out = run(bench, BOTH, exp("refused"))
    assert out.refused is not None
    result = out.result
    assert result.state is RunState.FAILED and not result.started
    assert [p["field"] for p in result.problems] == ["level"]
    assert result.held == {} and result.started_held == ("gate",)
    assert safe_calls(requests, first) == []
    assert not any("Outputs brought to zero" in (t or "") for t in out.logs())
    # the channel held before stays held, at what it was
    assert bench.role("gate").held == (0.5, "V") and bench.role("gate").output == 0.5
    assert filemeter.last(tmp_path / "m")["a"] == 0.5
    assert [h.role for h in bench.live.held()] == ["gate"]


def test_a_run_whose_experiment_never_ran_makes_nothing_safe(
    make_rig, tmp_path, run, requests
):
    bench = held_bench(make_rig, tmp_path, run)
    first = len(requests)
    # not saved: `_open_record` does not yet know the columns of a layout (step 4)
    out = run(bench, BOTH, exp("flaky_layout"), save=False)
    assert out.refused is None
    result = out.result
    assert result.state is RunState.FAILED and not result.started
    assert "changed its mind" in (result.error or "")
    assert safe_calls(requests, first) == []
    assert bench.role("gate").held == (0.5, "V") and bench.role("gate").output == 0.5
    assert filemeter.last(tmp_path / "m")["a"] == 0.5


def test_a_run_that_started_still_makes_its_channels_safe(
    make_rig, tmp_path, run, requests
):
    bench = rig.two_rig(make_rig, tmp_path)
    first = len(requests)
    out = run(bench, BOTH, exp("uses_gate"))
    assert out.result.started and out.result.state is RunState.DONE
    assert "m" in safe_calls(requests, first)
