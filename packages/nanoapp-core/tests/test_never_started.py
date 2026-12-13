"""A run whose experiment never started (M6.4 R10): no `safe` call, no zero line, a channel
kept before it stays kept, and a start the worker refused carries its problems."""

from nanoapp_core.runstate import RunState

from core_support import filemeter
from core_support.kept import exp
from core_support.lend import BOTH
from core_support.lend_run import two_rig


def kept_bench(make_rig, tmp_path, run):
    bench = two_rig(make_rig, tmp_path)
    run(bench, BOTH, exp("keeps_gate"), {"level": 0.5})
    assert bench.role("gate").kept == (0.5, "V")
    return bench


def safe_calls(requests, start):
    return [n for n, m in requests[start:] if m == "safe"]


def test_a_start_the_worker_refuses_with_problems_makes_nothing_safe(
    make_rig, tmp_path, run, requests
):
    bench = kept_bench(make_rig, tmp_path, run)
    first = len(requests)
    out = run(bench, BOTH, exp("refused"))
    assert out.refused is not None
    result = out.result
    assert result.state is RunState.FAILED and not result.started
    assert [p["field"] for p in result.problems] == ["level"]
    assert result.kept == {} and result.started_kept == ("gate",)
    assert safe_calls(requests, first) == []
    assert not any("Outputs brought to zero" in (t or "") for t in out.logs())
    # the channel kept before stays kept, at what it was
    assert bench.role("gate").kept == (0.5, "V") and bench.role("gate").output == 0.5
    assert filemeter.last(tmp_path / "m")["a"] == 0.5
    assert [h.role for h in bench.live.channels.kept()] == ["gate"]


def test_a_run_whose_experiment_never_ran_makes_nothing_safe(
    make_rig, tmp_path, run, requests
):
    bench = kept_bench(make_rig, tmp_path, run)
    first = len(requests)
    out = run(bench, BOTH, exp("flaky_layout"))
    assert out.refused is None
    result = out.result
    assert result.state is RunState.FAILED and not result.started
    assert "missing" in (result.error or "")
    assert safe_calls(requests, first) == []
    assert bench.role("gate").kept == (0.5, "V") and bench.role("gate").output == 0.5
    assert filemeter.last(tmp_path / "m")["a"] == 0.5


def test_a_run_that_started_still_makes_its_channels_safe(
    make_rig, tmp_path, run, requests
):
    bench = two_rig(make_rig, tmp_path)
    first = len(requests)
    out = run(bench, BOTH, exp("uses_gate"))
    assert out.result.started and out.result.state is RunState.DONE
    assert "m" in safe_calls(requests, first)
