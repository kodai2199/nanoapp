"""The runner's review fixes (M6.4 fix 3, F2): a run that never started touches nothing and
says so, the routing of list roles, endings against the driver, file names, the layout
notice, the author's error of a refused start, and the words and shapes of what it reports."""

import base64
import hashlib
import importlib.util
import json
import threading
from pathlib import Path

import pytest
from nanoapp_core import bench, plugins
from nanoapp_core import live as live_module
from nanoapp_core import environments
from nanoapp_core import runner as runner_module
from nanoapp_core.formcheck import Pick
from nanoapp_core.runner import Refused, Runner, SaveTo, Settings
from nanoapp_core.runstate import RunState
from nanoapp_core.worker import WorkerDied, WorkerProcess, WorkerRefused, WorkerTimeout
from nanoapp_sdk._protocol import RemoteError

HERE = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


held = _load("fix3_held_rig", HERE / "held_rig.py")
rigs = _load("fix3_roles_rig", HERE / "roles_rig.py")
make_rig, token, run, requests = held.make_rig, held.token, held.run, held.requests
rig_for = rigs.rig_for
exp, BOTH, filemeter = held.exp, held.BOTH, held.filemeter

SWEEP = "lockin-sweep:lockin_sweep:lockin_sweep"
PULSES = "pulses:pulses:pulses"
OLD = "sdk05:old_sweep:old_sweep"
FOLDERS = (rigs.TEST_PLUGINS, rigs.REAL_PLUGINS)
LIM = {"max_voltage": 10.0, "max_step": 0.5, "step_delay": 0.0}
SRC_LIMITS = {"max_level": 5.0, "max_step": 0.5, "step_delay": 0.0}


def held_bench(make_rig, tmp_path, run):
    """A bench whose gate a first run left held at 0.5 V."""
    bench_ = held.two_rig(make_rig, tmp_path)
    run(bench_, BOTH, exp("holds_gate"), {"level": 0.5})
    assert bench_.role("gate").held == (0.5, "V")
    return bench_


def safe_calls(requests, start):
    return [n for n, m in requests[start:] if m == "safe"]


def assert_untouched(bench_, out, requests, first, tmp_path):
    """The run never started: no `safe`, no zero line, the gate still held at 0.5 V."""
    result = out.result  # None when the start ended before any instrument was asked
    if result is not None:
        assert result.state is RunState.FAILED
        assert result.started is False
        assert result.held == {}
    assert safe_calls(requests, first) == []
    assert not any("brought to zero" in (t or "") for t in out.logs())
    assert bench_.role("gate").held == (0.5, "V")
    assert bench_.role("gate").output == 0.5
    assert filemeter.last(tmp_path / "m")["a"] == 0.5
    assert [h.role for h in bench_.live.held()] == ["gate"]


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
        if name == "holds":
            raise environments.EnvironmentProblem(name, "build-failed", "no env")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(environments, "ensure", ensure)


def _spawn_fails(monkeypatch):
    _only_experiment(monkeypatch, "start", lambda *_: WorkerDied("cannot start"))


def _no_hello(monkeypatch):
    _only_experiment(monkeypatch, "start", lambda *_: WorkerTimeout("no hello"))


def _declared_differs(monkeypatch):
    _only_experiment(
        monkeypatch, "check_declared", lambda *_: WorkerRefused("declared differs")
    )


def _start_in_start(monkeypatch, error):
    original = WorkerProcess.request

    def request(self, method, /, **params):
        if self.name == "experiment" and method == "start":
            raise error
        return original(self, method, **params)

    monkeypatch.setattr(WorkerProcess, "request", request)


def _dies_in_start(monkeypatch):
    _start_in_start(monkeypatch, WorkerDied("the worker ended"))


def _times_out_in_start(monkeypatch):
    _start_in_start(monkeypatch, WorkerTimeout("no answer to start"))


def _stop_in_start(monkeypatch):
    runners = []
    original_init = Runner.__init__

    def init(self, *args, **kwargs):
        runners.append(self)
        original_init(self, *args, **kwargs)

    monkeypatch.setattr(Runner, "__init__", init)

    def stopped(self, args, kwargs):
        runners[-1].stop()
        return WorkerDied("the worker ended")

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
    bench_ = held_bench(make_rig, tmp_path, run)
    setup, name = FAILURES[failure]
    setup(monkeypatch)
    first = len(requests)
    out = run(bench_, BOTH, exp(name))
    assert_untouched(bench_, out, requests, first, tmp_path)


def test_a_failed_start_that_sent_a_call_makes_that_instrument_safe(
    make_rig, tmp_path, run, requests, monkeypatch
):
    bench_ = held_bench(make_rig, tmp_path, run)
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
            raise WorkerTimeout("no answer to start")
        return original(self, method, **params)

    monkeypatch.setattr(WorkerProcess, "request", request)
    first = len(requests)
    out = run(bench_, BOTH, exp("uses_gate"))
    assert out.result.started is False
    assert safe_calls(requests, first) == ["m"]
    assert filemeter.last(tmp_path / "m")["a"] == 0.0


def _hold_drain(bench_, value=0.3):
    """The drain (on meter n) held too, by a kind that only holds, so a start may leave it out."""
    live = bench_.live
    with live._lock:
        live._held[("n", "a")] = live_module._Held(
            "drain", "n", "a", value, "V", "r0", blocking=False
        )
    assert {h.role for h in live._held.values()} == {"gate", "drain"}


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
            raise WorkerTimeout("no answer to start")
        return original(self, method, **params)

    monkeypatch.setattr(WorkerProcess, "request", request)


def test_a_never_started_run_that_made_an_instrument_safe_clears_its_holds_only(
    make_rig, tmp_path, run, requests, monkeypatch
):
    bench_ = held_bench(make_rig, tmp_path, run)
    _hold_drain(bench_)
    _moves_gate_then_times_out(monkeypatch)
    first = len(requests)
    out = run(bench_, BOTH, exp("uses_gate"))
    assert out.result is not None, out.refused
    assert out.result.started is False and out.result.safed == ("m",)
    assert safe_calls(requests, first) == ["m"]
    assert bench_.role("gate").held is None  # m was made safe: no longer held
    assert bench_.role("gate").output == 0.0
    assert {h.role for h in bench_.live._held.values()} == {"drain"}  # n: not asked


def test_a_never_started_run_that_made_nothing_safe_changes_no_hold(
    make_rig, tmp_path, run, requests, monkeypatch
):
    bench_ = held_bench(make_rig, tmp_path, run)
    _hold_drain(bench_)
    _times_out_in_start(monkeypatch)
    first = len(requests)
    out = run(bench_, BOTH, exp("uses_gate"))
    assert out.refused is not None and out.result.safed == ()
    assert safe_calls(requests, first) == []
    assert bench_.role("gate").held == (0.5, "V")
    assert bench_.role("gate").output == 0.5
    assert {h.role for h in bench_.live._held.values()} == {"gate", "drain"}


def test_the_result_and_the_record_say_a_run_that_never_started_did_not_run(
    make_rig, tmp_path, run, monkeypatch
):
    bench_ = held.two_rig(make_rig, tmp_path)
    _env_fails(monkeypatch)
    out = run(bench_, BOTH, exp("uses_gate"))
    assert out.refused is not None and out.result.started is False
    (record,) = (tmp_path / "data" / "Project").glob("*/run.json")
    saved = json.loads(record.read_text())
    assert saved["ran"] is False and saved["state"] == "failed"


def test_the_record_of_a_run_that_started_says_it_ran(make_rig, tmp_path, run):
    bench_ = held.two_rig(make_rig, tmp_path)
    out = run(bench_, BOTH, exp("uses_gate"))
    assert out.result.started is True
    (record,) = (tmp_path / "data" / "Project").glob("*/run.json")
    assert json.loads(record.read_text())["ran"] is True


# -- 3: routing -----------------------------------------------------------------------------


def test_each_pick_of_a_list_role_reaches_its_own_channel(rig_for):
    instrument = bench.Instrument(
        "lockin1", "sim-lock-in", "SIM830::1", {}, {}, check_every=0.0
    )
    roles = {
        "lockin": bench.ProjectRole("lockin1:ref", {"max_frequency": 102000.0}),
        "sources": bench.ProjectRole(
            channels=tuple(
                bench.ProjectChannel(c, SRC_LIMITS)
                for c in ("lockin1:aux1", "lockin1:aux2", "lockin1:aux3")
            )
        ),
    }
    rig = rig_for(
        rigs.compose({"lockin1": instrument}, roles), FOLDERS, env={"offline": False}
    )
    result = rig.run(
        SWEEP,
        {"tau": 0.01},
        roles={
            "sources": (
                Pick("lockin1:aux3", {"use": "fixed", "value": 0.3}, at_end="hold"),
                Pick("lockin1:aux1", {"use": "fixed", "value": 0.5}, at_end="hold"),
            )
        },
    )
    assert result.state is RunState.DONE and result.safe, result
    # what each channel was left at, read back from the driver at the end of the run
    assert result.held["sources[0]"]["value"] == 0.3  # the first pick: aux3
    assert result.held["sources[1]"]["value"] == 0.5  # the second pick: aux1


# -- absent list items -------------------------------------------------------------------


def _ghost_rig(rig_for):
    """A lock-in sweep bench whose second source is on an instrument this PC lacks."""
    instrument = bench.Instrument(
        "lockin1", "sim-lock-in", "SIM830::1", {}, {}, check_every=0.0
    )
    roles = {
        "lockin": bench.ProjectRole("lockin1:ref", {"max_frequency": 102000.0}),
        "sources": bench.ProjectRole(
            channels=(
                bench.ProjectChannel("lockin1:aux1", SRC_LIMITS),
                bench.ProjectChannel("ghost:aux2", SRC_LIMITS),
            )
        ),
    }
    built = rigs.compose({"lockin1": instrument}, roles)
    assert built.absent == {"sources[1]": "ghost"}
    return rig_for(built, FOLDERS, env={"offline": False})


def test_a_run_that_uses_a_list_item_on_a_missing_instrument_never_starts(rig_for):
    rig = _ghost_rig(rig_for)
    with pytest.raises(Refused, match=r"sources\[1\] is bound to ghost"):
        rig.runner.start(SWEEP, {"tau": 0.01})
    with pytest.raises(Refused, match=r"sources\[1\] is bound to ghost"):
        rig.runner.start(
            SWEEP,
            {"tau": 0.01},
            roles={"sources": (Pick("lockin1:aux1"), Pick("ghost:aux2"))},
        )
    assert rig.experiment_pids() == []


def test_a_run_whose_picks_leave_the_missing_item_out_starts(rig_for):
    rig = _ghost_rig(rig_for)
    result = rig.run(SWEEP, {"tau": 0.01}, roles={"sources": (Pick("lockin1:aux1"),)})
    assert result.state is RunState.DONE and result.safe, result


# -- 4: endings against the driver ------------------------------------------------------


def _zero_only_driver(tmp_path):
    """A copy of the simulated source meter whose SourceMeter can only end at zero."""
    import copy

    from nanoapp_sdk import manifest

    (base,) = [
        p for p in plugins.find([rigs.REAL_PLUGINS]) if p.name == "sim-source-meter"
    ]
    block = copy.deepcopy(next(e.declared for e in base.entries if e.kind == "driver"))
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


def test_an_ending_the_bound_driver_does_not_allow_refuses_the_start(rig_for, tmp_path):
    folder = _zero_only_driver(tmp_path)
    meter = bench.Instrument("x", "drv-zero", "SIM::1", {}, {}, check_every=0.0)
    built = rigs.compose(
        {"x": meter},
        {"gate": bench.ProjectRole("x:a", LIM), "drain": bench.ProjectRole("x:b", LIM)},
    )
    rig = rig_for(built, (folder, *FOLDERS), env={"offline": False})
    # the experiment's own copy of the kind allows "hold"; this driver's does not
    with pytest.raises(Refused) as caught:
        rig.runner.start(
            exp("holds_gate"), None, roles={"gate": Pick("x:a", at_end="hold")}
        )
    assert [p["field"] for p in caught.value.problems] == ["gate"]
    assert "hold" in caught.value.problems[0]["message"]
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
    built = rigs.compose(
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


@pytest.mark.parametrize(
    "name",
    ["CON.csv", "nul", "Aux.tar.gz", "com1.txt", "LPT9", "a<b", "a\x00b", "x.", "x "],
)
def test_the_runner_refuses_a_file_name_a_system_would_not_take(name):
    with pytest.raises(OSError):
        runner_module._input_name(name, set())
    assert runner_module._input_name("comet.csv", set()) == "comet.csv"


# -- 6: layout ---------------------------------------------------------------------------


def _fake_run():
    """A runner with a made-up run: its notices can be sent by hand; `drain()` waits until
    every event queued so far reached `on_event`."""
    events = []
    drained = threading.Event()

    def on_event(event):
        if event.kind == "drained":
            drained.set()
        else:
            events.append(event)

    runner = Runner(
        [HERE / "plugins"], rigs.compose({}, {}), on_event=on_event, settings=Settings()
    )
    fake = runner_module._Run("r1", {}, [])
    runner._run = fake

    def drain():
        runner._events.put(runner_module.Event("drained", None, {}))
        assert drained.wait(10)

    return runner, fake, events, drain


def test_only_the_first_layout_before_any_point_is_accepted():
    runner, fake, events, drain = _fake_run()
    try:
        layout = {"run": "r1", "columns": [{"name": "x", "unit": "V"}], "plots": []}
        runner._notice(None, "run.layout", layout)
        runner._notice(None, "run.layout", layout)  # repeated
        runner._notice(None, "run.points", {"run": "r1", "points": [{"x": 1}]})
        runner._notice(None, "run.layout", layout)  # late
        drain()
        kinds = [(e.kind, e.data.get("level")) for e in events]
        assert kinds == [
            ("layout", None),
            ("log", "warning"),
            ("points", None),
            ("log", "warning"),
        ]
        assert "layout" in events[1].data["text"]
    finally:
        fake.finished.set()
        runner.close()


# -- 7: the author's error of a refused start --------------------------------------------


def test_a_start_the_plugin_refuses_keeps_the_authors_error(make_rig, tmp_path, run):
    bench_ = held.two_rig(make_rig, tmp_path)
    out = run(bench_, BOTH, exp("check_raises"))
    detail = out.result.error_detail
    assert detail["type"] == "ValueError"
    assert detail["message"] == "the author's check broke"
    assert detail["file"].endswith("holds.py") and isinstance(detail["line"], int)
    assert out.result.problems == ()


def test_the_problems_of_a_refused_start_are_field_and_message(make_rig, tmp_path, run):
    bench_ = held.two_rig(make_rig, tmp_path)
    out = run(bench_, BOTH, exp("refused"))
    assert out.result.problems == (
        {"field": "level", "message": "this form is never right"},
    )
    assert out.refused.problems == out.result.problems


def test_a_call_for_an_unknown_role_says_role_not_instrument():
    runner, fake, _, _ = _fake_run()
    try:
        with pytest.raises(RemoteError) as caught:
            runner._serve(fake, "kind.call", {"run": "r1", "name": "nope"})
        assert "no role 'nope'" in caught.value.message
        assert "instrument" not in caught.value.message
    finally:
        fake.finished.set()
        runner.close()


# -- 8: protocol 2 ---------------------------------------------------------------------


def test_a_protocol_2_worker_is_sent_no_roles_in_start(rig_for, monkeypatch):
    sent = []
    original = WorkerProcess.request

    def spy(self, method, /, **params):
        if method == "start":
            sent.append((self.protocol, params))
        return original(self, method, **params)

    monkeypatch.setattr(WorkerProcess, "request", spy)
    sim = bench.Instrument("sim", "sim-source-meter", "SIM::1", {}, {}, check_every=0.0)
    built = rigs.compose({"sim": sim}, {"gate": bench.ProjectRole("sim:a", LIM)})
    rig = rig_for(built, FOLDERS, env={"offline": False})
    result = rig.run(OLD, {"stop": 0.5, "step": 0.5})
    assert result.state is RunState.DONE
    ((protocol, params),) = sent
    assert protocol == 2 and "roles" not in params


# -- 9: the held refusal -----------------------------------------------------------------


def test_a_held_channel_no_role_uses_is_refused_with_its_detail(rig_for):
    sim = bench.Instrument("sim", "sim-source-meter", "SIM::1", {}, {}, check_every=0.0)
    built = rigs.compose(
        {"sim": sim},
        {
            "gate": bench.ProjectRole("sim:a", LIM),
            "drain": bench.ProjectRole("sim:b", LIM),
        },
    )
    rig = rig_for(built, FOLDERS, env={"offline": False})
    with pytest.raises(Refused) as caught:  # the experiment uses the gate only
        rig.runner.start(OLD, {"stop": 0.5}, held={"sim:b": (0.4, "V")})
    assert caught.value.held == ("drain", "sim:b", 0.4, "V")
    assert rig.experiment_pids() == []
