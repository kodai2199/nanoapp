"""A run saved by the runner: record, table and log, however the run ends (M3 step 9)."""

import os
import shutil
import signal
import sys
from datetime import datetime
from pathlib import Path

import pytest

from nanoapp_core import table
from nanoapp_core.record import RECORD_FORMAT, RecordError, RecordWriter
from nanoapp_core.runstate import RunState
from nanoapp_core.errors import Refused
from nanoapp_core.problems import sentence

from core_support import filemeter
from core_support.crashes import (
    LONG,
    ZERO,
    bench,
    start_slow,
    wait_gone,
)
from core_support.runner import SLOW, WAIT, bench_data, exp, steps_within
from core_support.saving import USER, saved, target

HERE = Path(__file__).resolve().parent


linux_only = pytest.mark.skipif(sys.platform != "linux", reason="uses os.kill")
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="uses file modes")


def slow_rig(make, tmp_path, **instrument):
    return make(bench_data(tmp_path, limits=SLOW, **instrument))


def lines(run, source=None, level=None):
    """The messages of the run's log, filtered by source and level."""
    return [
        line["message"]
        for line in run.log()
        if (source is None or line["source"] == source)
        and (level is None or line["level"] == level)
    ]


def emitted(rig):
    """Every point as the experiment emitted it, with its ``elapsed``."""
    return [p for e in rig.of_kind("points") for p in e.data["points"]]


# A. a run that is done


def test_a_sweep_is_saved_whole(make, tmp_path):
    rig = slow_rig(make, tmp_path)
    save = target(tmp_path, name="S12", sample="chip 4", notes="first try")
    params = {"stop": 2, "step": 0.5, "drain_v": 0.25}
    result = rig.run(exp("tagged"), params, save=save)
    assert result.state is RunState.DONE and result.safe
    run = saved(rig, result)
    folder, record = result.folder, run.record
    assert folder.parent == save.project and folder.parent.is_dir()
    assert folder.name.startswith(datetime.now().strftime("%Y-%m-%d_"))
    assert folder.name.endswith("_tagged_S12_drain_v=0.25V")
    points = emitted(rig)
    assert len(points) == 5
    assert record["run"] == result.run and record["format"] == RECORD_FORMAT
    # bench keys in `source.bench` only, and `experiment` in `made_by`
    assert set(record["source"]) == {"bench"}
    assert not {"experiment", "roles", "instruments", "safe", "no_limits"} & set(record)
    assert (record["name"], record["sample"], record["notes"]) == (
        "S12",
        "chip 4",
        "first try",
    )
    assert record["user"] == USER and record["project"] == "Graphene FETs"
    experiment = record["made_by"]
    assert (experiment["plugin"], experiment["entry"]) == (
        "scenarios",
        "scenarios:tagged",
    )
    assert experiment["name"] == "Tagged" and experiment["kind"] == "experiment"
    assert [(p["name"], p["value"]) for p in record["parameters"]] == [
        ("start", 0.0),
        ("stop", 2.0),
        ("step", 0.5),
        ("drain_v", 0.25),
    ]
    bench_record = record["source"]["bench"]
    assert [(r["name"], r["channel"]) for r in bench_record["roles"]] == [
        ("gate", "a"),
        ("drain", "b"),
    ]
    (instrument,) = bench_record["instruments"]
    assert instrument["name"] == "m" and instrument["plugin"] == "file-source-meter"
    assert instrument["address"] == str(tmp_path / "m")
    assert instrument["limits"] == {"gate": SLOW, "drain": SLOW}
    assert [c["name"] for c in record["columns"]] == ["vg", "vd", "i", "elapsed"]
    assert record["plots"] == [["vg", "i"]] and record["in_name"] == ["drain_v"]
    assert record["started"] <= record["ended"] and record["offset"]
    assert bench_record["safe"] is True and bench_record["not_safe"] == []
    assert record["error"] is None and bench_record["no_limits"] is None
    assert record["points"] == 5
    rows = run.table().to_pylist()
    assert rows == points
    elapsed = [row["elapsed"] for row in rows]
    assert elapsed == sorted(elapsed)
    # ramp steps are the driver's, not points
    assert len(filemeter.voltages(tmp_path / "m")) > 3 * len(rows)
    messages = lines(run)
    assert "State: starting" in messages and "State: done" in messages
    assert all(line["source"] == "core" for line in run.log())
    # a second run in the same project gets a folder of its own
    again = rig.run(exp("tagged"), params, save=save)
    assert again.folder != folder and again.folder.parent == save.project


# B. every other ending


def test_a_stopped_run_is_saved_as_stopped(make, tmp_path):
    rig = slow_rig(make, tmp_path)
    start_slow(rig, save=target(tmp_path))
    assert rig.runner.stop() is True
    result = rig.finish()
    assert result.state is RunState.STOPPED and result.safe
    run = saved(rig, result)
    assert run.record["source"]["bench"]["safe"] is True and run.record["error"] is None
    assert run.record["state"] == "stopped" and run.record["format"] == RECORD_FORMAT
    assert run.table().to_pylist() == emitted(rig)
    assert 1 <= run.record["points"] < 21
    assert "State: stopping" in lines(run) and "State: stopped" in lines(run)
    assert filemeter.last(tmp_path / "m") == ZERO


def test_an_error_of_the_author_keeps_its_file_and_line(make, tmp_path):
    rig = make()
    result = rig.run(exp("divides"), save=target(tmp_path))
    assert result.state is RunState.FAILED and result.safe
    run = saved(rig, result)
    assert run.record["state"] == "failed"
    assert run.record["error"] == result.error
    assert run.table().to_pylist() == emitted(rig) and run.record["points"] == 1
    (error,) = [line for line in run.log() if line["level"] == "error"]
    assert error["source"] == "experiment" and error["message"] == result.error
    assert error["where"] == f"scenarios.py:{result.error_detail['line']}"
    assert "State: failed" in lines(run)


def test_a_print_and_a_raw_command_are_in_the_log(make, tmp_path):
    rig = make()
    result = rig.run(exp("prints"), save=target(tmp_path))
    run = saved(rig, result)
    assert "hello from the experiment" in lines(run, "experiment")
    asked = rig.run(exp("asks"), save=target(tmp_path))
    assert asked.state is RunState.DONE
    assert saved(rig, asked).table().to_pylist() == emitted(rig)[-1:]


@linux_only
def test_a_killed_experiment_is_saved_as_a_crash(make, tmp_path):
    rig = slow_rig(make, tmp_path)
    start_slow(rig, save=target(tmp_path))
    (pid,) = rig.experiment_pids()
    os.kill(pid, signal.SIGKILL)
    result = rig.finish()
    assert result.state is RunState.FAILED and result.safe
    run = saved(rig, result)
    assert "exit code" in run.record["error"]
    assert run.record["error"] == sentence(result.error)
    (error,) = [line for line in run.log() if line["level"] == "error"]
    assert error["source"] == "core" and error["message"] == sentence(result.error)
    assert run.table().to_pylist() == emitted(rig)
    assert filemeter.last(tmp_path / "m") == ZERO


@linux_only
def test_a_driver_killed_mid_run_is_saved_with_its_recovery(make, tmp_path):
    rig = make(bench(tmp_path))
    start_slow(rig, save=target(tmp_path))
    (pid,) = set(rig.runner.worker_pids()) - set(rig.experiment_pids())
    os.kill(pid, signal.SIGKILL)
    result = rig.finish()
    assert result.state is RunState.FAILED and result.safe
    run = saved(rig, result)
    assert (
        run.record["source"]["bench"]["safe"] is True
        and run.record["source"]["bench"]["not_safe"] == []
    )
    core = lines(run, "core")
    assert any(m.startswith("m stopped answering: ") for m in core), core
    assert "m was started again and reconnected" in core
    assert "m is at its safe state" in core
    assert run.table().to_pylist() == emitted(rig)


def test_a_meter_that_cannot_be_zeroed_is_saved_as_not_safe_on_every_system(
    make, tmp_path
):
    """The same record as above, with no process killed (so also on Windows and macOS)."""
    rig = make(bench(tmp_path))
    directory = tmp_path / "m"
    start_slow(rig, save=target(tmp_path))
    filemeter.set_flags(directory, fail=["set_voltage"])  # the zero fails too
    result = rig.finish()
    assert result.state is RunState.FAILED and result.safe is False
    assert len(result.not_safe) >= 1
    run = saved(rig, result)  # its record says the state the run ended in
    assert run.record["source"]["bench"]["safe"] is False
    assert run.record["source"]["bench"]["not_safe"] == [
        sentence(item) for item in result.not_safe
    ]
    assert sentence(result.not_safe[0]).startswith("gate (m:a): ")


def test_a_paused_and_resumed_run_is_one_table(make, tmp_path):
    rig = slow_rig(make, tmp_path)
    params = {"stop": 6, "step": 1}
    rig.runner.start(exp("sweep"), params, save=target(tmp_path))
    rig.wait_for(lambda events: rig.count_points() >= 1)
    rig.runner.pause()
    rig.wait_event("run", state="paused")
    rig.runner.resume()
    rig.wait_event("run", state="running", timeout=WAIT)
    result = rig.finish()
    assert result.state is RunState.DONE
    run = saved(rig, result)
    rows = run.table().to_pylist()
    assert rows == emitted(rig) and len(rows) == 7
    assert [row["vg"] for row in rows] == [float(n) for n in range(7)]
    states = [m for m in lines(run) if m.startswith("State: ")]
    assert "State: paused" in states
    assert states.index("State: paused") < len(states) - 1
    assert states[-1] == "State: done"


def test_a_run_without_limits_says_so_in_its_record_and_log(make, tmp_path):
    rig = make(bench_data(tmp_path, limits={}))
    result = rig.run(exp("sweep"), save=target(tmp_path), accept_no_limits=True)
    assert result.state is RunState.DONE
    run = saved(rig, result)
    no_limits = run.record["source"]["bench"]["no_limits"]
    assert no_limits["instruments"] == ["m:a", "m:b"]
    assert no_limits["accepted"] and "responsibility" in no_limits["text"]
    (warning,) = [line for line in run.log() if line["level"] == "warning"]
    assert warning["message"] == no_limits["text"] and warning["source"] == "core"


# C. a run that cannot be saved


def test_a_start_that_fails_after_the_folder_is_made_leaves_a_failed_record(
    make, tmp_path
):
    rig = make(bench_data(tmp_path, connect_timeout=0.3))
    (tmp_path / "m").mkdir()
    filemeter.set_flags(tmp_path / "m", hang=["connect"])
    with pytest.raises(Refused) as caught:
        rig.runner.start(exp("sweep"), save=target(tmp_path))
    assert caught.value.problem.code == "instrument-not-connected"
    folder = rig.runner.run_folder()
    assert folder is not None and rig.runner.worker_pids() == []
    run = table.open_run(folder)
    assert not run.interrupted_now
    assert run.record["state"] == "failed"
    assert "not connected" in run.record["error"]
    assert run.record["error_code"] == "instrument-not-connected"
    assert run.record["error_facts"]["instrument"] == "m"
    assert run.record["ended"] and run.record["points"] == 0
    assert run.table().num_rows == 0
    assert "State: failed" in lines(run)


def test_a_limit_the_driver_refuses_leaves_a_failed_record(make, tmp_path):
    rig = make(bench_data(tmp_path, limits={"max_voltage": 10, "bogus": 1}))
    with pytest.raises(Refused) as caught:
        rig.runner.start(exp("sweep"), save=target(tmp_path))
    assert caught.value.problem.code == "instrument-refused-run"
    run = table.open_run(rig.runner.run_folder())
    assert run.record["state"] == "failed" and "bogus" in run.record["error"]
    assert run.record["source"]["bench"]["safe"] is True
    assert run.record["error_code"] == "instrument-refused-run"
    assert run.record["error_facts"]["instrument"] == "m"
    assert "bogus" in run.record["error_facts"]["said"]
    assert lines(run, level="error") == [run.record["error"]]
    (entry,) = [x for x in run.log() if x["level"] == "error"]
    assert entry["key"] == "run-error"
    assert entry["args"] == {
        "code": "instrument-refused-run",
        "facts": run.record["error_facts"],
    }
    assert filemeter.voltages(tmp_path / "m") == []


@posix_only
@pytest.mark.skipif(
    sys.platform != "win32" and os.geteuid() == 0, reason="root ignores file modes"
)
def test_a_read_only_project_refuses_the_run_before_any_voltage(make, tmp_path):
    rig = make()
    save = target(tmp_path)
    save.project.mkdir(parents=True)
    save.project.chmod(0o500)
    try:
        with pytest.raises(Refused, match=r"cannot be saved.*Graphene FETs"):
            rig.runner.start(exp("sweep"), save=save)
    finally:
        save.project.chmod(0o700)
    assert filemeter.voltages(tmp_path / "m") == []
    assert rig.runner.worker_pids() == [] and rig.experiment_pids() == []
    assert rig.runner.run_folder() is None and not list(save.project.iterdir())
    assert rig.runner.wait(0.1) is None and rig.of_kind("run") == []


def test_a_project_that_is_a_file_refuses_the_run_before_any_voltage(make, tmp_path):
    rig = make()
    save = target(tmp_path)
    save.project.parent.mkdir(parents=True)
    save.project.write_text("not a folder", encoding="utf-8")
    with pytest.raises(Refused, match=r"cannot be saved.*Graphene FETs"):
        rig.runner.start(exp("sweep"), save=save)
    assert filemeter.voltages(tmp_path / "m") == []
    assert rig.runner.worker_pids() == [] and rig.experiment_pids() == []
    assert rig.runner.run_folder() is None and rig.of_kind("run") == []
    # the runner is still usable
    assert rig.run(exp("sweep"), {"stop": 1}).state is RunState.DONE


def test_a_write_that_fails_stops_the_run_safely(make, tmp_path, monkeypatch):
    original = RecordWriter.points
    batches = []

    def failing(self, batch):
        batches.append(len(batch))
        if len(batches) > 2:
            raise RecordError(
                self._folder / "points.jsonl", OSError(28, "No space left on device")
            )
        original(self, batch)

    monkeypatch.setattr(RecordWriter, "points", failing)
    rig = slow_rig(make, tmp_path)
    rig.runner.start(exp("sweep"), LONG, save=target(tmp_path))
    result = rig.finish()
    assert result.state is RunState.FAILED and result.safe and result.not_safe == ()
    assert result.error.startswith("The data could not be saved: Could not write ")
    assert result.error.endswith(
        "No space left on device. The points up to then are kept."
    )
    assert result.error_detail["type"] == "RecordError"
    assert rig.of_kind("run")[-1].data["error"] == result.error
    assert any(
        e.data.get("level") == "error" and e.data["text"] == result.error
        for e in rig.of_kind("log")
    )
    run = saved(rig, result)
    assert (
        run.record["error"] == result.error
        and run.record["source"]["bench"]["safe"] is True
    )
    assert run.table().to_pylist() == emitted(rig)[: sum(batches[:2])]
    assert lines(run, level="error") == [result.error]
    directory = tmp_path / "m"
    assert filemeter.last(directory) == ZERO
    assert steps_within(filemeter.voltages(directory), SLOW["max_step"])
    wait_gone(rig.experiment_pids())


@pytest.mark.skipif(sys.platform == "win32", reason="Windows keeps an open folder")
def test_a_run_folder_removed_mid_run_stops_the_run_safely(make, tmp_path):
    rig = slow_rig(make, tmp_path)
    start_slow(rig, save=target(tmp_path))
    folder = rig.runner.run_folder()
    shutil.rmtree(folder)
    result = rig.finish()
    assert result.state is RunState.FAILED and result.safe
    assert result.error.startswith("The data could not be saved: ")
    assert result.error.endswith("The points up to then are kept.")
    assert result.folder == folder and not folder.exists()
    directory = tmp_path / "m"
    assert filemeter.last(directory) == ZERO
    assert steps_within(filemeter.voltages(directory), SLOW["max_step"])
    wait_gone(rig.experiment_pids())


# D. no saving asked


def test_a_runner_without_save_writes_nothing(make, tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    rig = make()
    result = rig.run(exp("sweep"))
    assert result.state is RunState.DONE and result.folder is None
    assert rig.runner.run_folder() is None
    assert list(data.iterdir()) == []
    assert not any(e.data.get("level") for e in rig.of_kind("log"))
