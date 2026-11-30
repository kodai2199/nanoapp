"""A run saved by the session: record, table and log, however the run ends (M3 step 9)."""

import importlib.util
import os
import shutil
import signal
import sys
from datetime import datetime
from pathlib import Path

import pytest

from nanoapp_core import table
from nanoapp_core.record import RecordError, RecordWriter
from nanoapp_core.runstate import RunState
from nanoapp_core.session import Refused, SaveTo

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helpers = load("test_session_helpers_saving", HERE / "test_session.py")
crashes = load("test_crashes_helpers_saving", HERE / "test_crashes.py")
filemeter = helpers.filemeter
exp = helpers.exp
make = helpers.make  # the fixture: a Rig over real workers
bench_data = helpers.bench_data
steps_within = helpers.steps_within
SLOW = helpers.SLOW
LONG = crashes.LONG
ZERO = crashes.ZERO
WAIT = helpers.WAIT
linux_only = pytest.mark.skipif(sys.platform != "linux", reason="uses os.kill")
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="uses file modes")
USER = {"folder": "Giulio", "name": "Giulio"}


def target(tmp_path, **fields):
    return SaveTo(
        tmp_path / "data" / "Graphene FETs",
        user=USER,
        group_name="Graphene FETs",
        **fields,
    )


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


def saved(rig, result):
    assert result.folder is not None and rig.session.run_folder() == result.folder
    stored = table.open_run(result.folder)
    assert not stored.interrupted_now
    assert not (result.folder / "points.jsonl").exists()  # sealed
    assert stored.record["state"] == result.state.value
    return stored


def start_slow(rig, **kwargs):
    run = rig.session.start(exp("sweep"), LONG, **kwargs)
    rig.wait_for(lambda events: rig.count_points() >= 1)
    return run


# A. a run that is done


def test_a_sweep_is_saved_whole(make, tmp_path):
    rig = slow_rig(make, tmp_path)
    save = target(tmp_path, name="S12", sample="chip 4", notes="first try")
    params = {"stop": 2, "step": 0.5, "drain_v": 0.25}
    result = rig.run(exp("tagged"), params, save=save)
    assert result.state is RunState.DONE and result.safe

    run = saved(rig, result)
    folder, record = result.folder, run.record
    assert folder.parent == save.group and folder.parent.is_dir()
    assert folder.name.startswith(datetime.now().strftime("%Y-%m-%d_"))
    assert folder.name.endswith("_tagged_S12_drain_v=0.25V")

    points = emitted(rig)
    assert len(points) == 5
    assert record["run"] == result.run and record["format"] == 1
    assert (record["name"], record["sample"], record["notes"]) == (
        "S12",
        "chip 4",
        "first try",
    )
    assert record["user"] == USER and record["group"] == "Graphene FETs"
    experiment = record["experiment"]
    assert (experiment["plugin"], experiment["entry"]) == (
        "scenarios",
        "scenarios:tagged",
    )
    assert experiment["name"] == "Tagged" and experiment["version"] == "0.1.0"
    assert experiment["sdk"]
    assert record["parameters"] == [
        {"name": "start", "value": 0.0, "unit": "V"},
        {"name": "stop", "value": 2.0, "unit": "V"},
        {"name": "step", "value": 0.5, "unit": "V"},
        {"name": "drain_v", "value": 0.25, "unit": "V"},
    ]
    assert record["roles"] == [
        {"name": "gate", "role": "SourceMeter", "instrument": "m", "channel": "a"},
        {"name": "drain", "role": "SourceMeter", "instrument": "m", "channel": "b"},
    ]
    (instrument,) = record["instruments"]
    assert instrument["name"] == "m" and instrument["driver"] == "file-source-meter"
    assert instrument["address"] == str(tmp_path / "m")
    assert instrument["identity"] and instrument["sdk"] and instrument["version"]
    assert instrument["limits"] == {"gate": SLOW, "drain": SLOW}
    assert record["columns"] == [
        {"name": "vg", "unit": "V"},
        {"name": "vd", "unit": "V"},
        {"name": "i", "unit": "A"},
        {"name": "elapsed", "unit": "s"},
    ]
    assert record["plots"] == [["vg", "i"]] and record["in_name"] == ["drain_v"]
    assert record["started"] <= record["ended"] and record["offset"]
    assert record["safe"] is True and record["not_safe"] == []
    assert record["error"] is None and record["no_limits"] is None
    assert record["points"] == 5
    assert set(record["app"]) == {"core", "system", "python"}

    rows = run.table().to_pylist()
    assert rows == points
    elapsed = [row["elapsed"] for row in rows]
    assert elapsed == sorted(elapsed)
    # the ramp steps of the driver are not points
    assert len(filemeter.voltages(tmp_path / "m")) > 3 * len(rows)

    messages = lines(run)
    assert "State: starting" in messages and "State: done" in messages
    assert all(line["source"] == "core" for line in run.log())

    # a second run in the same group gets a folder of its own
    again = rig.run(exp("tagged"), params, save=save)
    assert again.folder != folder and again.folder.parent == save.group


# B. every other ending


def test_a_stopped_run_is_saved_as_aborted(make, tmp_path):
    rig = slow_rig(make, tmp_path)
    start_slow(rig, save=target(tmp_path))
    assert rig.session.stop() is True
    result = rig.finish()
    assert result.state is RunState.ABORTED and result.safe
    run = saved(rig, result)
    assert run.record["safe"] is True and run.record["error"] is None
    assert run.table().to_pylist() == emitted(rig)
    assert 1 <= run.record["points"] < 21
    assert "State: stopping" in lines(run) and "State: aborted" in lines(run)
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
    (error,) = [line for line in run.log() if line["level"] == "error"]
    assert error["source"] == "core" and error["message"] == result.error
    assert run.table().to_pylist() == emitted(rig)
    assert filemeter.last(tmp_path / "m") == ZERO


@linux_only
def test_a_driver_killed_mid_run_is_saved_with_its_recovery(make, tmp_path):
    rig = make(crashes.bench(tmp_path))
    start_slow(rig, save=target(tmp_path))
    (pid,) = set(rig.session.worker_pids()) - set(rig.experiment_pids())
    os.kill(pid, signal.SIGKILL)
    result = rig.finish()
    assert result.state is RunState.FAILED and result.safe
    run = saved(rig, result)
    assert run.record["safe"] is True and run.record["not_safe"] == []
    core = lines(run, "core")
    assert any(m.startswith("m stopped answering: ") for m in core), core
    assert "m was started again and reconnected" in core
    assert "m is at its safe state" in core
    assert run.table().to_pylist() == emitted(rig)


@linux_only
def test_an_instrument_not_made_safe_is_saved_as_not_safe(make, tmp_path):
    rig = make(crashes.bench(tmp_path))
    (tmp_path / "m").mkdir()
    filemeter.set_flags(tmp_path / "m", fail_connect_from=2)
    start_slow(rig, save=target(tmp_path))
    os.kill(crashes.driver_pid(rig), signal.SIGKILL)
    result = rig.finish()
    assert result.state is RunState.FAILED and result.safe is False
    run = saved(rig, result)
    assert run.record["safe"] is False
    assert run.record["not_safe"] == list(result.not_safe) and len(result.not_safe) == 1
    assert result.not_safe[0] in lines(run, "core")


def test_a_meter_that_cannot_be_zeroed_is_saved_as_not_safe_on_every_system(
    make, tmp_path
):
    """The same record as above, with no process killed (so also on Windows and macOS)."""
    rig = make(crashes.bench(tmp_path))
    directory = tmp_path / "m"
    start_slow(rig, save=target(tmp_path))
    filemeter.set_flags(directory, fail=["set_voltage"])  # the zero fails too
    result = rig.finish()
    assert result.state is RunState.FAILED and result.safe is False
    assert len(result.not_safe) >= 1
    run = saved(rig, result)  # its record says the state the run ended in
    assert run.record["safe"] is False
    assert run.record["not_safe"] == list(result.not_safe)
    assert result.not_safe[0].startswith("gate (m:a): ")


def test_a_paused_and_resumed_run_is_one_table(make, tmp_path):
    rig = slow_rig(make, tmp_path)
    params = {"stop": 6, "step": 1}
    rig.session.start(exp("sweep"), params, save=target(tmp_path))
    rig.wait_for(lambda events: rig.count_points() >= 1)
    rig.session.pause()
    rig.wait_event("run", state="paused")
    rig.session.resume()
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


def test_a_driver_line_is_in_the_log_under_its_instrument(make, tmp_path):
    rig = make()
    result = rig.run(exp("asks"), save=target(tmp_path))
    run = saved(rig, result)
    sources = {line["source"] for line in run.log()}
    assert sources <= {"core", "experiment", "driver:m"}


def test_a_run_without_limits_says_so_in_its_record_and_log(make, tmp_path):
    rig = make(bench_data(tmp_path, limits={}))
    result = rig.run(exp("sweep"), save=target(tmp_path), accept_no_limits=True)
    assert result.state is RunState.DONE
    run = saved(rig, result)
    no_limits = run.record["no_limits"]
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
    with pytest.raises(Refused, match=r"Instrument m.*no answer"):
        rig.session.start(exp("sweep"), save=target(tmp_path))
    folder = rig.session.run_folder()
    assert folder is not None and rig.session.worker_pids() == []
    run = table.open_run(folder)
    assert not run.interrupted_now
    assert run.record["state"] == "failed" and "no answer" in run.record["error"]
    assert run.record["ended"] and run.record["points"] == 0
    assert run.table().num_rows == 0
    assert "State: failed" in lines(run)


def test_a_limit_the_driver_refuses_leaves_a_failed_record(make, tmp_path):
    rig = make(bench_data(tmp_path, limits={"max_voltage": 10, "bogus": 1}))
    with pytest.raises(Refused, match="bogus"):
        rig.session.start(exp("sweep"), save=target(tmp_path))
    run = table.open_run(rig.session.run_folder())
    assert run.record["state"] == "failed" and "bogus" in run.record["error"]
    assert run.record["safe"] is True
    assert lines(run, level="error") == [run.record["error"]]
    assert filemeter.voltages(tmp_path / "m") == []


@posix_only
@pytest.mark.skipif(
    sys.platform != "win32" and os.geteuid() == 0, reason="root ignores file modes"
)
def test_a_read_only_group_refuses_the_run_before_any_voltage(make, tmp_path):
    rig = make()
    save = target(tmp_path)
    save.group.mkdir(parents=True)
    save.group.chmod(0o500)
    try:
        with pytest.raises(Refused, match=r"cannot be saved.*Graphene FETs"):
            rig.session.start(exp("sweep"), save=save)
    finally:
        save.group.chmod(0o700)
    assert filemeter.voltages(tmp_path / "m") == []
    assert rig.session.worker_pids() == [] and rig.experiment_pids() == []
    assert rig.session.run_folder() is None and not list(save.group.iterdir())
    assert rig.session.wait(0.1) is None and rig.of_kind("run") == []


def test_a_group_that_is_a_file_refuses_the_run_before_any_voltage(make, tmp_path):
    rig = make()
    save = target(tmp_path)
    save.group.parent.mkdir(parents=True)
    save.group.write_text("not a folder", encoding="utf-8")
    with pytest.raises(Refused, match=r"cannot be saved.*Graphene FETs"):
        rig.session.start(exp("sweep"), save=save)
    assert filemeter.voltages(tmp_path / "m") == []
    assert rig.session.worker_pids() == [] and rig.experiment_pids() == []
    assert rig.session.run_folder() is None and rig.of_kind("run") == []
    # the session is still usable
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
    rig.session.start(exp("sweep"), LONG, save=target(tmp_path))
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
    assert run.record["error"] == result.error and run.record["safe"] is True
    assert run.table().to_pylist() == emitted(rig)[: sum(batches[:2])]
    assert lines(run, level="error") == [result.error]
    directory = tmp_path / "m"
    assert filemeter.last(directory) == ZERO
    assert steps_within(filemeter.voltages(directory), SLOW["max_step"])
    crashes.wait_gone(rig.experiment_pids())


@pytest.mark.skipif(sys.platform == "win32", reason="Windows keeps an open folder")
def test_a_run_folder_removed_mid_run_stops_the_run_safely(make, tmp_path):
    rig = slow_rig(make, tmp_path)
    start_slow(rig, save=target(tmp_path))
    folder = rig.session.run_folder()
    shutil.rmtree(folder)
    result = rig.finish()
    assert result.state is RunState.FAILED and result.safe
    assert result.error.startswith("The data could not be saved: ")
    assert result.error.endswith("The points up to then are kept.")
    assert result.folder == folder and not folder.exists()
    directory = tmp_path / "m"
    assert filemeter.last(directory) == ZERO
    assert steps_within(filemeter.voltages(directory), SLOW["max_step"])
    crashes.wait_gone(rig.experiment_pids())


# D. no saving asked


def test_a_session_without_save_writes_nothing(make, tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    rig = make()
    result = rig.run(exp("sweep"))
    assert result.state is RunState.DONE and result.folder is None
    assert rig.session.run_folder() is None
    assert list(data.iterdir()) == []
    assert not any(e.data.get("level") for e in rig.of_kind("log"))
