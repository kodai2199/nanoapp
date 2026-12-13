"""How a run starts and what a start that is refused leaves: a run that never started touches
nothing and says so, a failed record leaves no folder, one file-name rule for the core and
the SDK, the author's error of a refused start, and the words and shapes it reports."""

from __future__ import annotations

import base64
import hashlib
import json
import pytest
from core_support.roles import FOLDERS, ghost_rig, fake_run
from nanoapp_core import (
    bench,
    environments,
    plugins,
    runner as runner_module,
)
from nanoapp_core.errors import Refused
from nanoapp_core.formcheck import Pick
from nanoapp_core.live.records import _Kept
from nanoapp_core.runner import Runner, SaveTo
from nanoapp_core.runstate import RunState
from nanoapp_core.worker import WorkerDied, WorkerProcess, WorkerRefused, WorkerTimeout
from nanoapp_sdk.wire import RemoteError
from core_support import filemeter
from core_support.kept import exp
from core_support.lend import BOTH
from core_support.lend_run import two_rig
from core_support.roles import REAL_PLUGINS, compose
from pathlib import Path
from nanoapp_core.record import RecordError
from nanoapp_sdk.spec import ParamSpec
from nanoapp_sdk.file import file_name_problem
from nanoapp_sdk.problem import Problem


PULSES = "pulses:pulses:pulses"
GATE_ONLY = "keeps:keeps:uses_gate"
LIM = {"max_voltage": 10.0, "max_step": 0.5, "step_delay": 0.0}
_ENDED = Problem("not-running", {"name": "experiment", "exit_code": -9, "tail": []})
_NO_ANSWER = Problem(
    "call-timeout", {"name": "experiment", "method": "start", "seconds": 30}
)


def kept_bench(make_rig, tmp_path, run):
    """A bench whose gate a first run left kept at 0.5 V."""
    bench_ = two_rig(make_rig, tmp_path)
    run(bench_, BOTH, exp("keeps_gate"), {"level": 0.5})
    assert bench_.role("gate").kept == (0.5, "V")
    return bench_


def safe_calls(requests, start):
    return [n for n, m in requests[start:] if m == "safe"]


def assert_untouched(bench_, out, requests, first, tmp_path):
    """The run never started: no `safe`, no zero line, the gate still kept at 0.5 V."""
    result = out.result  # None when the start ended before any instrument was asked
    if result is not None:
        assert result.state is RunState.FAILED
        assert result.started is False
        assert result.kept == {}
    assert safe_calls(requests, first) == []
    assert not any("brought to zero" in (t or "") for t in out.logs())
    assert bench_.role("gate").kept == (0.5, "V")
    assert bench_.role("gate").output == 0.5
    assert filemeter.last(tmp_path / "m")["a"] == 0.5
    assert [h.role for h in bench_.live.channels.kept()] == ["gate"]


# -- 1, 2: never started ---------------------------------------------------------------


def _only_experiment(monkeypatch, method, make_error):
    """Make `WorkerProcess.<method>` raise `make_error(self)` for the experiment's worker."""
    original = getattr(WorkerProcess, method)

    def patched(self, *args, **kwargs):
        if self.name == "experiment":
            raise make_error(self, args, kwargs)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(WorkerProcess, method, patched)


def _env_fails(monkeypatch):
    original = environments.ensure

    def ensure(name, *args, **kwargs):
        if name == "keeps":
            raise environments.EnvironmentProblem(name, "build-failed", "no env")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(environments, "ensure", ensure)


def _spawn_fails(monkeypatch):
    _only_experiment(
        monkeypatch,
        "start",
        lambda *_: WorkerDied(
            Problem("cannot-start", {"name": "experiment", "detail": "no"})
        ),
    )


def _no_hello(monkeypatch):
    _only_experiment(
        monkeypatch,
        "start",
        lambda *_: WorkerTimeout(
            Problem("no-hello", {"name": "experiment", "seconds": 20})
        ),
    )


def _declared_differs(monkeypatch):
    _only_experiment(
        monkeypatch,
        "check_declared",
        lambda *_: WorkerRefused(
            Problem(
                "manifest-differs",
                {"name": "experiment", "fields": ["name"], "folder": "keeps"},
            )
        ),
    )


def _start_in_start(monkeypatch, error):
    original = WorkerProcess.request

    def request(self, method, /, **params):
        if self.name == "experiment" and method == "start":
            raise error
        return original(self, method, **params)

    monkeypatch.setattr(WorkerProcess, "request", request)


def _dies_in_start(monkeypatch):
    _start_in_start(monkeypatch, WorkerDied(_ENDED))


def _times_out_in_start(monkeypatch):
    _start_in_start(monkeypatch, WorkerTimeout(_NO_ANSWER))


def _stop_in_start(monkeypatch):
    runners = []
    original_init = Runner.__init__

    def init(self, *args, **kwargs):
        runners.append(self)
        original_init(self, *args, **kwargs)

    monkeypatch.setattr(Runner, "__init__", init)

    def stopped(self, args, kwargs):
        runners[-1].stop()
        return WorkerDied(_ENDED)

    _only_experiment(monkeypatch, "check_declared", stopped)


def _stop_before_begin(monkeypatch):
    original = Runner._connect_used

    def connect(self, used):
        original(self, used)
        self.stop()

    monkeypatch.setattr(Runner, "_connect_used", connect)


FAILURES = {
    "environment": (_env_fails, "uses_gate"),
    "spawn": (_spawn_fails, "uses_gate"),
    "hello": (_no_hello, "uses_gate"),
    "declared": (_declared_differs, "uses_gate"),
    "death": (_dies_in_start, "uses_gate"),
    "timeout": (_times_out_in_start, "uses_gate"),
    "stop": (_stop_in_start, "uses_gate"),
    "stop-early": (_stop_before_begin, "uses_gate"),
    "author-error": (lambda monkeypatch: None, "check_raises"),
    "problems": (lambda monkeypatch: None, "refused"),
    "not-started": (lambda monkeypatch: None, "flaky_layout"),
}


@pytest.mark.parametrize("failure", FAILURES)
def test_a_run_that_fails_before_its_start_was_accepted_touches_nothing(
    failure, make_rig, tmp_path, run, requests, monkeypatch
):
    bench_ = kept_bench(make_rig, tmp_path, run)
    setup, name = FAILURES[failure]
    setup(monkeypatch)
    first = len(requests)
    out = run(bench_, BOTH, exp(name))
    assert_untouched(bench_, out, requests, first, tmp_path)


def test_a_failed_start_that_sent_a_call_makes_that_instrument_safe(
    make_rig, tmp_path, run, requests, monkeypatch
):
    bench_ = kept_bench(make_rig, tmp_path, run)
    original = WorkerProcess.request

    def request(self, method, /, **params):
        if self.name == "experiment" and method == "start":
            # the experiment got as far as moving the gate before it stopped answering
            self._on_request(
                "kind.call",
                {
                    "run": params["run"],
                    "name": "gate",
                    "method": "set_voltage",
                    "args": [0.7],
                },
            )
            raise WorkerTimeout(_NO_ANSWER)
        return original(self, method, **params)

    monkeypatch.setattr(WorkerProcess, "request", request)
    first = len(requests)
    out = run(bench_, BOTH, exp("uses_gate"))
    assert out.result.started is False
    assert safe_calls(requests, first) == ["m"]
    assert filemeter.last(tmp_path / "m")["a"] == 0.0


def _keep_drain(bench_, value=0.3):
    """The drain (on meter n) kept too, by a kind that only keeps, so a start may leave it out."""
    live = bench_.live
    with live._lock:
        live.channels.keep(_Kept("drain", "n", "a", value, "V", "r0", blocking=False))
    assert live.channels.kept_roles() == {"gate", "drain"}


def _moves_gate_then_times_out(monkeypatch):
    original = WorkerProcess.request

    def request(self, method, /, **params):
        if self.name == "experiment" and method == "start":
            self._on_request(
                "kind.call",
                {
                    "run": params["run"],
                    "name": "gate",
                    "method": "set_voltage",
                    "args": [0.7],
                },
            )
            raise WorkerTimeout(_NO_ANSWER)
        return original(self, method, **params)

    monkeypatch.setattr(WorkerProcess, "request", request)


def test_a_never_started_run_that_made_an_instrument_safe_clears_its_kept_channels_only(
    make_rig, tmp_path, run, requests, monkeypatch
):
    bench_ = kept_bench(make_rig, tmp_path, run)
    _keep_drain(bench_)
    _moves_gate_then_times_out(monkeypatch)
    first = len(requests)
    out = run(bench_, BOTH, exp("uses_gate"))
    assert out.result is not None, out.refused
    assert out.result.started is False and out.result.safed == ("m",)
    assert safe_calls(requests, first) == ["m"]
    assert bench_.role("gate").kept is None  # m was made safe: no longer kept
    assert bench_.role("gate").output == 0.0
    assert bench_.live.channels.kept_roles() == {"drain"}  # n: not asked


def test_a_never_started_run_that_made_nothing_safe_changes_no_kept_channel(
    make_rig, tmp_path, run, requests, monkeypatch
):
    bench_ = kept_bench(make_rig, tmp_path, run)
    _keep_drain(bench_)
    _times_out_in_start(monkeypatch)
    first = len(requests)
    out = run(bench_, BOTH, exp("uses_gate"))
    assert out.refused is not None and out.result.safed == ()
    assert safe_calls(requests, first) == []
    assert bench_.role("gate").kept == (0.5, "V")
    assert bench_.role("gate").output == 0.5
    assert bench_.live.channels.kept_roles() == {"gate", "drain"}


def test_the_result_and_the_record_say_a_run_that_never_started_did_not_run(
    make_rig, tmp_path, run, monkeypatch
):
    bench_ = two_rig(make_rig, tmp_path)
    _env_fails(monkeypatch)
    out = run(bench_, BOTH, exp("uses_gate"))
    assert out.refused is not None and out.result.started is False
    (record,) = (tmp_path / "data" / "Project").glob("*/run.json")
    saved = json.loads(record.read_text())
    assert saved["ran"] is False and saved["state"] == "failed"


def test_the_record_of_a_run_that_started_says_it_ran(make_rig, tmp_path, run):
    bench_ = two_rig(make_rig, tmp_path)
    out = run(bench_, BOTH, exp("uses_gate"))
    assert out.result.started is True
    (record,) = (tmp_path / "data" / "Project").glob("*/run.json")
    assert json.loads(record.read_text())["ran"] is True


# -- 3: routing -----------------------------------------------------------------------------


# -- absent list items -------------------------------------------------------------------


# -- 4: at_end against the driver ------------------------------------------------------


def _zero_only_driver(tmp_path):
    """A copy of the simulated source meter whose SourceMeter can only end at zero."""

    from nanoapp_sdk.tooling import manifest

    (base,) = [p for p in plugins.find([REAL_PLUGINS]) if p.name == "sim-source-meter"]
    block = next(e.spec for e in base.entries if e.kind == "driver").to_data()
    block["entry"] = "drv_zero:Drv"
    for kind in block["kinds"]:
        if kind["name"] == "SourceMeter":
            kind["at_end"] = ["zero"]
    folder = tmp_path / "plugins" / "drv-zero"
    folder.mkdir(parents=True)
    (folder / "pyproject.toml").write_text(
        '[project]\nname = "drv-zero"\nversion = "1.0"\n\n'
        '[tool.nanoapp]\nentries = ["drv_zero:Drv"]\n\n' + manifest.render([block]),
        encoding="utf-8",
    )
    return tmp_path / "plugins"


def test_an_at_end_the_bound_driver_does_not_allow_refuses_the_start(rig_for, tmp_path):
    folder = _zero_only_driver(tmp_path)
    meter = bench.Instrument("x", "drv-zero", "SIM::1", {}, {}, check_every=0.0)
    built = compose(
        {"x": meter},
        {"gate": bench.ProjectRole("x:a", LIM), "drain": bench.ProjectRole("x:b", LIM)},
    )
    rig = rig_for(built, (folder, *FOLDERS), env={"offline": False})
    # the experiment's own copy of the kind allows "keep"; this driver's does not
    with pytest.raises(Refused) as caught:
        rig.runner.start(
            exp("keeps_gate"), None, roles={"gate": Pick("x:a", at_end="keep")}
        )
    assert [p["field"] for p in caught.value.problems] == ["gate"]
    assert "keep" in caught.value.problems[0]["message"]
    assert rig.experiment_pids() == []


# -- 5: the files of `inputs/` -------------------------------------------------------------


def _file(name, data=b"0.0\n1.0\n"):
    return {
        "name": name,
        "data": base64.b64encode(data).decode(),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def _pulses_rig(rig_for):
    smu = bench.Instrument("sim", "sim-source-meter", "SIM::1", {}, {}, check_every=0.0)
    built = compose(
        {"sim": smu},
        {
            "gate": bench.ProjectRole("sim:a", LIM),
            "bias": bench.ProjectRole("sim:b", LIM),
        },
    )
    return rig_for(built, FOLDERS, env={"offline": False})


def _pulses(rig, project, name):
    return rig.runner.start(
        PULSES,
        {"voltages": _file(name), "bias_points": 2},
        save=SaveTo(
            project,
            user={"folder": "G", "name": "G"},
            project_name="P",
            name="e",
        ),
    )


@pytest.mark.parametrize(
    "name",
    [
        "CON.csv",
        "nul",
        "Aux.tar.gz",
        "com1.txt",
        "LPT9.x",
        "a<b.csv",
        'a"b.csv',
        "a:b.csv",
        "a|b.csv",
        "a?b.csv",
        "a*b.csv",
        "a\x01b.csv",
        "trailing.",
        "trailing ",
        "a" * 300 + ".csv",
        "a\x00b",
        "x.",
        "C:x",
        "a.txt ",
    ],
)
def test_a_file_name_no_system_accepts_is_refused_and_leaves_no_folder(
    name, rig_for, tmp_path
):
    rig = _pulses_rig(rig_for)
    project = tmp_path / "data" / "P"
    with pytest.raises(Refused):
        _pulses(rig, project, name)
    assert list(project.rglob("*")) == []
    assert rig.experiment_pids() == []


# -- 6: layout ---------------------------------------------------------------------------


# -- 7: the author's error of a refused start --------------------------------------------


def test_a_start_the_plugin_refuses_keeps_the_authors_error(make_rig, tmp_path, run):
    bench_ = two_rig(make_rig, tmp_path)
    out = run(bench_, BOTH, exp("check_raises"))
    detail = out.result.error_detail
    assert detail["type"] == "ValueError"
    assert detail["message"] == "the author's check broke"
    assert detail["file"].endswith("keeps.py") and isinstance(detail["line"], int)
    assert out.result.problems == ()


def test_the_problems_of_a_refused_start_are_field_and_message(make_rig, tmp_path, run):
    bench_ = two_rig(make_rig, tmp_path)
    out = run(bench_, BOTH, exp("refused"))
    assert out.result.problems == (
        {"field": "level", "message": "this form is never right"},
    )
    assert out.refused.problems == out.result.problems


def test_a_call_for_an_unknown_role_says_role_not_instrument():
    runner, fake, _, _ = fake_run()
    try:
        with pytest.raises(RemoteError) as caught:
            runner._serve(
                fake, "kind.call", {"run": "r1", "name": "nope", "method": "read"}
            )
        assert "no role 'nope'" in caught.value.message
        assert "instrument" not in caught.value.message
    finally:
        fake.finished.set()
        runner.close()


# -- 9: the kept refusal -----------------------------------------------------------------


def test_a_kept_channel_no_role_uses_is_refused_with_its_detail(rig_for):
    sim = bench.Instrument("sim", "sim-source-meter", "SIM::1", {}, {}, check_every=0.0)
    built = compose(
        {"sim": sim},
        {
            "gate": bench.ProjectRole("sim:a", LIM),
            "drain": bench.ProjectRole("sim:b", LIM),
        },
    )
    rig = rig_for(built, FOLDERS, env={"offline": False})
    with pytest.raises(Refused) as caught:  # the experiment uses the gate only
        rig.runner.start(GATE_ONLY, {"level": 0.2}, kept={"sim:b": (0.4, "V")})
    assert caught.value.problem == Problem(
        "kept", {"role": "drain", "channel": "sim:b", "value": 0.4, "unit": "V"}
    )
    assert rig.experiment_pids() == []


# -- 1: a run that ran is started -----------------------------------------------------------


def test_a_worker_saying_never_started_cannot_hide_a_call_or_a_point():
    run = runner_module._Run("r1", {}, ["a"])
    run.live = True
    run.begun = ["a"]
    run.never_started = True
    assert run.unstarted() and run.safe_targets() == []
    run.routed.add("a")  # a call was routed: hardware may have moved
    assert not run.unstarted() and run.safe_targets() == ["a"]
    run.routed.clear()
    run.points_seen = True  # data arrived
    assert not run.unstarted() and run.safe_targets() == ["a"]


def test_a_start_not_accepted_stays_unstarted_even_with_a_routed_call():
    run = runner_module._Run("r1", {}, ["a"])
    run.begun = ["a"]
    run.routed.add("a")  # live is False: a start that timed out
    assert run.unstarted() and run.safe_targets() == ["a"]


# -- 2: no leftover run folder --------------------------------------------------------------


def _start_pulses(rig, project):
    return rig.runner.start(
        PULSES,
        {"voltages": _file("v.csv"), "bias_points": 2},
        save=SaveTo(project, user={"folder": "G", "name": "G"}, project_name="P"),
    )


def test_a_record_writer_that_fails_leaves_no_run_folder(
    rig_for, tmp_path, monkeypatch
):
    def refuse(folder, record):
        raise RecordError(folder / "run.json", OSError(28, "no room"))

    monkeypatch.setattr(runner_module, "RecordWriter", refuse)
    rig = _pulses_rig(rig_for)
    with pytest.raises(Refused, match="no room"):
        _start_pulses(rig, tmp_path / "project")
    assert list((tmp_path / "project").iterdir()) == []
    assert rig.experiment_pids() == []


def test_any_error_in_the_record_leaves_no_run_folder(rig_for, tmp_path, monkeypatch):
    def broken(*args):
        raise RecordError(Path("inputs/v.csv"), OSError(28, "cannot copy"))

    monkeypatch.setattr(runner_module.Runner, "_record_parameters", broken)
    rig = _pulses_rig(rig_for)
    with pytest.raises(Refused, match="cannot copy"):
        _start_pulses(rig, tmp_path / "project")
    assert list((tmp_path / "project").iterdir()) == []

    def surprising(*args):
        raise ValueError("odd")

    monkeypatch.setattr(runner_module.Runner, "_record_parameters", surprising)
    with pytest.raises(ValueError):
        _start_pulses(rig, tmp_path / "project")
    assert list((tmp_path / "project").iterdir()) == []


# -- 3, 5: a missing list item and a kept list item -----------------------------------------


# -- 4: no call once the end began ----------------------------------------------------------


def test_a_call_arriving_once_the_run_is_ending_is_refused(rig_for):
    rig = ghost_rig(rig_for)
    run = runner_module._Run("r1", {"gate": ("lockin1", "aux1")}, ["lockin1"])
    run.ending = True
    params = {"run": "r1", "name": "gate", "method": "set", "args": [0.1]}
    with pytest.raises(RemoteError) as caught:
        rig.runner._serve(run, "kind.call", params)
    assert caught.value.type == "StaleRun"
    assert run.routed == set()


# -- 6: one file-name rule ------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [".csv", "a\x85b", "CON.txt", "a.", "café.csv", "", "..", "C:x", "a.txt ", "v.csv"],
)
def test_the_core_and_the_sdk_judge_a_file_name_alike(name):
    problem = file_name_problem(name)
    _, refusal = ParamSpec("f", "file").convert({"name": name, "data": b"x"})
    assert (refusal == Problem("bad-file-name", {"name": name})) is (
        problem is not None
    )
