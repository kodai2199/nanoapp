"""The core's own log lines carry a stable key and its args beside the English text, in the
file and in the live events, so the app can word them in its language."""

import importlib.util
import os
import signal
import sys
from pathlib import Path

import pytest
from nanoapp_core.record import LOG, BenchSnapshot, RecordWriter, read_log
from nanoapp_core.jsonio import read_json
from nanoapp_core.runstate import RunState
from nanoapp_core.table import append_log, open_run

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


saving = load("test_saving_helpers_log_keys", HERE / "test_saving.py")
kept = load("kept_rig_log_keys", HERE / "kept_rig.py")
make = saving.make  # the fixtures
make_rig, token, run = kept.make_rig, kept.token, kept.run
linux_only = pytest.mark.skipif(sys.platform != "linux", reason="uses os.kill")
STARTED = "2026-11-28T13:02:13.512+00:00"
RECORD = {
    "run": "r1",
    "name": "S12",
    "columns": [{"name": "vg", "unit": "V"}, {"name": "elapsed", "unit": "s"}],
    "made_by": {"kind": "experiment"},
    "started": STARTED,
    "source": {"bench": BenchSnapshot(safe=True).to_json()},
}


def keyed(lines):
    """The log lines with a key: `{key: [line, ...]}`."""
    out = {}
    for line in lines:
        if "key" in line:
            out.setdefault(line["key"], []).append(line)
    return out


def of_run(run):
    return keyed(run.log())


def live(events):
    """The keyed `log` events: `{key: [event data, ...]}`."""
    out = {}
    for e in events:
        if e.kind == "log" and "key" in e.data:
            out.setdefault(e.data["key"], []).append(e.data)
    return out


# the writer and the table


def test_a_keyed_line_has_its_key_and_args_and_an_unkeyed_one_has_neither(tmp_path):
    w = RecordWriter(tmp_path, RECORD)
    w.log("info", "core", "State: done", key="state", args={"state": "done"})
    w.log("info", "core", "No limits", key="no-limits")
    w.log("info", "experiment", "plain")
    w.close()
    one, two, three = read_log(tmp_path / LOG)
    assert (one["key"], one["args"], one["message"]) == (
        "state",
        {"state": "done"},
        "State: done",
    )
    assert (two["key"], two["args"]) == ("no-limits", {})
    assert "key" not in three and "args" not in three


def test_append_log_writes_the_key_of_a_tuple_item_only(tmp_path):
    (tmp_path / LOG).write_text("")
    append_log(
        tmp_path, ["plain", ("worded", "interrupted", {}), ("x", "state", {"a": 1})]
    )
    plain, worded, third = read_log(tmp_path / LOG)
    assert "key" not in plain and "args" not in plain and plain["message"] == "plain"
    assert (worded["key"], worded["args"], worded["message"]) == (
        "interrupted",
        {},
        "worded",
    )
    assert third["args"] == {"a": 1}


def test_an_interrupted_run_is_completed_with_the_interrupted_key(tmp_path):
    folder = tmp_path / "run"
    folder.mkdir()
    writer = RecordWriter(folder, RECORD)
    writer.points([{"vg": 1.0, "elapsed": 0.25}])
    for out in writer._outs:  # the process "died": run.json stays running
        out.close()
    assert read_json(folder / "run.json")["state"] == "running"
    stored = open_run(folder)
    assert stored.interrupted_now
    last = read_log(folder / LOG)[-1]
    assert (last["key"], last["args"]) == ("interrupted", {})
    assert last["message"].startswith("The run was interrupted")


# real runs


def test_a_done_run_logs_its_states_with_keys(make, tmp_path):
    rig = make(saving.bench_data(tmp_path, limits=saving.SLOW))
    result = rig.run(saving.exp("sweep"), save=saving.target(tmp_path))
    assert result.state is RunState.DONE
    stored = saving.saved(rig, result)
    states = [(line["message"], line["args"]) for line in of_run(stored)["state"]]
    assert ("State: done", {"state": "done"}) in states
    assert all(m == f"State: {a['state']}" for m, a in states)
    sent = [(d["text"], d["args"]) for d in live(rig.events)["state"]]
    assert sent == states


def test_a_failed_run_says_which_outputs_it_zeroed(make_rig, tmp_path, run):
    bench = kept.two_rig(make_rig, tmp_path)
    out = run(bench, kept.BOTH, kept.exp("keeps_then_fails"))
    assert out.result.state is RunState.FAILED
    stored = open_run(out.result.folder)
    (line,) = of_run(stored)["outputs-zeroed"]
    assert {"name": "gate", "value": 0.0, "unit": "V"} in line["args"]["outputs"]
    assert line["message"].startswith("Outputs brought to zero:")
    assert "gate 0.000 V" in line["message"]
    (event,) = [e for e in live(out.events)["outputs-zeroed"]]
    assert event["text"] == line["message"] and event["args"] == line["args"]


def test_a_run_that_keeps_a_channel_on_says_so_with_a_key(make_rig, tmp_path, run):
    bench = kept.two_rig(make_rig, tmp_path)
    out = run(bench, kept.BOTH, kept.exp("keeps_gate"), {"level": 0.5})
    assert out.result.state is RunState.DONE
    stored = open_run(out.result.folder)
    (line,) = of_run(stored)["kept-on"]
    assert line["args"] == {"name": "gate", "value": 0.5, "unit": "V"}
    assert line["message"].startswith("gate kept on")
    (event,) = live(out.events)["kept-on"]
    assert event["text"] == line["message"] and event["args"] == line["args"]
    for zeroed in of_run(stored).get("outputs-zeroed", []):
        assert "gate" not in [o["name"] for o in zeroed["args"]["outputs"]]


@linux_only
def test_a_lost_instrument_is_logged_with_keys(make, tmp_path):
    rig = make(saving.crashes.bench(tmp_path))
    saving.start_slow(rig, save=saving.target(tmp_path))
    (pid,) = set(rig.runner.worker_pids()) - set(rig.experiment_pids())
    os.kill(pid, signal.SIGKILL)
    result = rig.finish()
    assert result.state is RunState.FAILED and result.safe
    stored = saving.saved(rig, result)
    keys = of_run(stored)
    # the line of the loss, then the run's own error line (same key, see the test below)
    lost, ending = keys["stopped-answering"]
    assert ending["level"] == "error" and ending["args"] == lost["args"]
    assert lost["args"]["name"] == "m"
    assert lost["message"] == f"m stopped answering: {lost['args']['reason']}"
    assert lost["args"]["reasonCode"] == "process-ended"  # the window words it
    assert lost["args"]["reasonFacts"]["exit_code"] == -9
    assert [(x["message"], x["args"]) for x in keys["restarted"]] == [
        ("m was started again and reconnected", {"name": "m"})
    ]
    assert [(x["message"], x["args"]) for x in keys["safe"]] == [
        ("m is at its safe state", {"name": "m"})
    ]
    assert "not-safe" not in keys
    for key in ("stopped-answering", "restarted", "safe"):  # the window gets them too
        assert [d["args"] for d in live(rig.events)[key]] == [
            x["args"] for x in keys[key]
        ]


@linux_only
def test_a_run_that_lost_an_instrument_ends_with_its_code_and_facts(make, tmp_path):
    rig = make(saving.crashes.bench(tmp_path))
    saving.start_slow(rig, save=saving.target(tmp_path))
    (pid,) = set(rig.runner.worker_pids()) - set(rig.experiment_pids())
    os.kill(pid, signal.SIGKILL)
    result = rig.finish()
    assert result.state is RunState.FAILED
    # the run's own error keeps the code, so a window words it (a switch re-words it)
    assert result.error.code == "stopped-answering"
    assert result.error.facts["name"] == "m"
    assert result.error.facts["reasonCode"] == "process-ended"
    assert result.error.facts["reasonFacts"]["exit_code"] == -9
    assert str(result.error).startswith("Instrument m stopped answering: ")
    # its line in the log has the same key and facts, in the file and in the live events
    stored = saving.saved(rig, result)
    last = [x for x in stored.log() if x["level"] == "error"][-1]
    assert last["key"] == "stopped-answering"
    assert last["args"]["reasonCode"] == "process-ended"
    assert last["message"] == str(result.error)
    final = [d for d in live(rig.events)["stopped-answering"]][-1]
    assert final["args"] == last["args"]
    # and the record's own reason has them too, so the Runs screen words it
    assert stored.record["error"] == str(result.error)
    assert stored.record["error_code"] == "stopped-answering"
    assert stored.record["error_facts"]["name"] == "m"
    assert stored.record["error_facts"]["reasonCode"] == "process-ended"
    assert stored.record["error_facts"]["reasonFacts"]["exit_code"] == -9


@linux_only
def test_an_instrument_not_made_safe_is_logged_with_its_problem(make, tmp_path):
    rig = make(saving.crashes.bench(tmp_path))
    (tmp_path / "m").mkdir()
    saving.filemeter.set_flags(tmp_path / "m", fail_connect_from=2)
    saving.start_slow(rig, save=saving.target(tmp_path))
    os.kill(saving.crashes.driver_pid(rig), signal.SIGKILL)
    result = rig.finish()
    assert result.safe is False
    stored = saving.saved(rig, result)
    (line,) = of_run(stored)["not-safe"]
    assert line["message"] == result.not_safe[0]
    assert line["message"] == (
        f"m: could not be brought to its safe state: {line['args']['problem']}"
    )
    assert line["args"]["name"] == "m"
    assert "safe" not in of_run(stored) and "restarted" not in of_run(stored)


def test_a_run_without_limits_logs_the_no_limits_key(make, tmp_path):
    rig = make(saving.bench_data(tmp_path, limits={}))
    result = rig.run(
        saving.exp("sweep"), save=saving.target(tmp_path), accept_no_limits=True
    )
    assert result.state is RunState.DONE
    stored = saving.saved(rig, result)
    (line,) = of_run(stored)["no-limits"]
    assert line["args"] == {} and "responsibility" in line["message"]
    (event,) = live(rig.events)["no-limits"]
    assert event["text"] == line["message"] and event["args"] == {}


def test_an_experiment_killed_after_the_grace_logs_the_overdue_key(make, tmp_path):
    rig = make(stop_grace=0.5)
    rig.runner.start(saving.exp("ignores_stop"), save=saving.target(tmp_path))
    rig.wait_event("points")
    assert rig.runner.stop() is True
    result = rig.finish(saving.WAIT)
    assert result.state is RunState.ABORTED
    stored = saving.saved(rig, result)
    (line,) = of_run(stored)["stop-overdue"]
    assert line["args"] == {"seconds": 0.5}
    assert line["message"] == (
        "The experiment did not stop within 0.5 s; its process is killed."
    )


def test_a_driver_that_refuses_to_be_made_safe_is_said_as_the_plugin_s(make, tmp_path):
    rig = make(saving.crashes.bench(tmp_path))
    saving.start_slow(rig, save=saving.target(tmp_path))
    saving.filemeter.set_flags(tmp_path / "m", fail=["set_voltage"])
    result = rig.finish()
    assert result.safe is False
    entry = result.not_safe[0]
    assert entry.startswith("gate (m:a): ")
    # the sentence keeps its code, and the driver's words apart from our own
    assert entry.code == "driver-said"
    assert entry.facts["role"] == "gate" and entry.facts["where"] == "m:a"
    assert entry == f"gate (m:a): {entry.facts['detail']}"
    assert "told to fail" in entry.facts["detail"]
    # the saved log says it with the same facts, so the record can word it
    stored = saving.saved(rig, result)
    lines = [x for x in of_run(stored)["not-safe"] if x["args"]["problem"] == entry]
    assert lines
    args = lines[0]["args"]
    assert args["problemCode"] == "driver-said"
    assert args["problemFacts"] == dict(entry.facts)
    assert args["name"] == "m"
    assert lines[0]["message"] == f"m: could not be brought to its safe state: {entry}"
