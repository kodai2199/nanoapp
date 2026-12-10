"""A Stop is never lost: asked at every phase boundary of a run, the run always ends.

The phases: before the record's folder is made, after it is made, before the worker's process
exists, once start() has the worker going, at the first point, and while the run is made safe.
For an analysis and for an experiment alike the run ends (stopped, or done when the Stop came
too late), the record gets its ending, the instruments are made safe and no worker is left.
Each phase is hit through a hook on the runner, never by a sleep.
"""

import importlib.util
import threading
from pathlib import Path

import pytest
from nanoapp_core import analyses, table
from nanoapp_core import runner as runner_module
from nanoapp_core.errors import StoppedBeforeStart
from nanoapp_core.record import read_record
from nanoapp_core.runner import SaveTo
from nanoapp_core.runstate import RunState

HERE = Path(__file__).resolve().parent


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helpers = load("test_runner_helpers_stop_phases", "test_runner.py")
early = load("test_runner_early_stop_helpers_phases", "test_runner_early_stop.py")
runs_of = load("test_analyses_run_helpers_phases", "test_analyses_run.py")

filemeter = helpers.filemeter
exp = helpers.exp
make = helpers.make  # the fixture: a Rig over real workers
bench_data = helpers.bench_data
SLOW = helpers.SLOW
WAIT = helpers.WAIT
rig = runs_of.rig  # the fixtures of the analysis tests
data, project, runs = runs_of.data, runs_of.project, runs_of.runs
USER = {"folder": "Giulio", "name": "Giulio"}
ZERO = {"a": 0.0, "b": 0.0}

PHASES = [
    "before_folder",  # nothing made yet
    "folder_made",  # the folder and record exist, no worker
    "before_worker",  # the instruments (if any) began; the worker's process is not there
    "worker_up",  # start() has the worker going, before it returns
    "first_point",  # the run is going
    "making_safe",  # the run is over and is being made safe
]


def stop_from_a_thread(runner):
    thread = threading.Thread(target=runner.stop, name="stopper")
    thread.start()
    thread.join(WAIT)
    assert not thread.is_alive(), "stop() did not return"


def arm(runner, monkeypatch, phase):
    """Make the runner call stop() the first time `phase` is reached."""
    fired = []

    def fire():
        if not fired:
            fired.append(phase)
            stop_from_a_thread(runner)

    if phase in ("before_folder", "folder_made"):
        real_open = runner._open_record

        def open_record(*args, **kwargs):
            if phase == "before_folder":
                fire()
            try:
                return real_open(*args, **kwargs)
            finally:
                if phase == "folder_made":
                    fire()

        monkeypatch.setattr(runner, "_open_record", open_record)
    elif phase == "before_worker":
        real_ensure = runner_module.environments.ensure

        def ensure(*args, **kwargs):
            if runner._run is not None:  # the drivers' environments are made earlier
                fire()
            return real_ensure(*args, **kwargs)

        monkeypatch.setattr(runner_module.environments, "ensure", ensure)
    elif phase == "worker_up":
        real_begin = runner._begin

        def begin(*args, **kwargs):
            run = real_begin(*args, **kwargs)
            fire()
            return run

        monkeypatch.setattr(runner, "_begin", begin)
    else:
        real_emit = runner._emit

        def emit(kind, run, **data):
            real_emit(kind, run, **data)
            if phase == "first_point" and kind == "points":
                fire()
            if phase == "making_safe" and (kind, data.get("state")) == (
                "run",
                "making safe",
            ):
                fire()

        monkeypatch.setattr(runner, "_emit", emit)
    return fired


# Before the run exists the Stop is remembered: start() ends unstarted, by raising.
UNSTARTED = ("before_folder", "folder_made")


def assert_unstarted(runner, phase, calls=()):
    """start() raised StoppedBeforeStart: nothing began; the folder says "aborted"."""
    assert list(calls) == []  # no instrument was asked anything
    assert runner._starting is False and runner.stop() is False
    # the record is made whenever the Stop came while start() ran: it is then closed aborted
    folder = runner.run_folder()
    assert folder is not None, phase
    assert read_record(folder).raw["state"] == "aborted"
    assert not table.open_run(folder).interrupted_now


def assert_ended_cleanly(result, fired):
    assert fired, "the phase was never reached"
    assert result.state in (RunState.ABORTED, RunState.DONE), result
    assert result.error is None, result.error
    assert result.safe and not result.not_safe
    assert result.folder is not None
    stored = table.open_run(result.folder)
    assert stored.record["state"] == result.state.value
    assert not stored.interrupted_now
    assert read_record(result.folder).raw["state"] == result.state.value


# --- an experiment ---------------------------------------------------------------------


@pytest.mark.parametrize("phase", PHASES)
def test_a_stop_at_every_phase_ends_an_experiment(make, tmp_path, monkeypatch, phase):
    rig = make(bench_data(tmp_path, limits=SLOW))
    runner = rig.runner
    calls = early.watch(runner)
    fired = arm(runner, monkeypatch, phase)
    # making safe: a short run, over by itself; the others: one that would last long
    stop_at = 2 if phase == "making_safe" else 20
    save = SaveTo(
        tmp_path / "data" / "Project", user=USER, project_name="Project", name="stop"
    )
    if phase in UNSTARTED:
        with pytest.raises(StoppedBeforeStart):
            runner.start(exp("sweep"), {"stop": stop_at, "step": 1}, save=save)
        assert fired
        assert_unstarted(runner, phase, calls)
        assert [name for name, _ in rig.pids if name == "experiment"] == []
        assert filemeter.voltages(tmp_path / "m") == []
        return
    runner.start(exp("sweep"), {"stop": stop_at, "step": 1}, save=save)
    result = rig.finish()

    assert_ended_cleanly(result, fired)
    if phase != "making_safe":
        assert result.state is RunState.ABORTED
    assert rig.states()[-1] == result.state.value
    assert filemeter.last(tmp_path / "m") in (ZERO, None)
    # whatever began is made safe once and ended once; nothing is touched before it began
    assert calls.count(("m", "run.begin")) == calls.count(("m", "run.end"))
    assert calls.count(("m", "safe")) <= 1 and calls.count(("m", "run.end")) <= 1
    early.assert_no_experiment(rig)
    assert runner.stop() is False
    assert runner._starting is False


# --- an analysis -----------------------------------------------------------------------


@pytest.mark.parametrize("phase", PHASES)
def test_a_stop_at_every_phase_ends_an_analysis(rig, runs, monkeypatch, phase):
    r = rig()
    fired = arm(r.runner, monkeypatch, phase)
    ref = runs_of.MEAN if phase == "making_safe" else "means:means:slow"
    if phase in UNSTARTED:
        with pytest.raises(StoppedBeforeStart):
            analyses.run_analysis(r.runner, ref, list(runs))
        assert fired
        assert_unstarted(r.runner, phase)
        return
    analyses.run_analysis(r.runner, ref, list(runs))
    result = r.finish()

    assert_ended_cleanly(result, fired)
    if phase != "making_safe":
        assert result.state is RunState.ABORTED
    assert r.runner.stop() is False
    assert r.runner._starting is False
    # the fixture checks that no worker process is left
