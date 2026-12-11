"""M8 4a: an analysis run end to end through a real worker process, no bench."""

import importlib.util
import json
import threading
import time
from pathlib import Path

import pytest

from nanoapp_core import analyses, instruments, samples, table
from nanoapp_core import runner as runner_module
from nanoapp_core.bench import Bench
from nanoapp_core.datafolder import DataFolder
from nanoapp_core.record import Inputs, read_record
from nanoapp_core.runner import Runner, RunSettings
from nanoapp_core.errors import Refused
from nanoapp_core.runstate import RunState
from nanoapp_core.worker import WorkerProcess


def load(name, filename):
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).with_name(filename)
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


support = load("analyses_support", "analyses_support.py")
rigs = load("roles_rig_for_analyses", "roles_rig.py")
make_run, sweep = support.make_run, support.sweep
MEAN = "means:means:mean"
FET = {"vg": "V", "ids": "A", "elapsed": "s"}
WAIT = support.WAIT


class Rig:
    """A runner with no bench, its events, and the worker processes it started."""

    def __init__(self, pids):
        self.events = []
        self.pids = pids
        self.cond = threading.Condition()
        self.runner = Runner(
            [support.TEST_PLUGINS],
            Bench({}, {}),
            on_event=self.on_event,
            settings=RunSettings(env=support.ENV, stop_grace=2.0),
        )

    def on_event(self, event):
        with self.cond:
            self.events.append(event)
            self.cond.notify_all()

    def wait_for(self, predicate, timeout=WAIT):
        with self.cond:
            return self.cond.wait_for(lambda: predicate(list(self.events)), timeout)

    def points(self):
        with self.cond:
            return [
                p for e in self.events if e.kind == "points" for p in e.data["points"]
            ]

    def finish(self, timeout=WAIT):
        result = self.runner.wait(timeout)
        assert result is not None, "the analysis did not end"
        return result


@pytest.fixture
def rig(monkeypatch):
    rigs_made, pids = [], []

    class Recorded(WorkerProcess):
        def start(self, hello_timeout=20.0):
            try:
                return super().start(hello_timeout)
            finally:
                if self.pid is not None:
                    pids.append((self.name, self.pid))

    monkeypatch.setattr(runner_module, "WorkerProcess", Recorded)
    monkeypatch.setattr(instruments, "WorkerProcess", Recorded)

    def make():
        found = Rig(pids)
        rigs_made.append(found)
        return found

    yield make
    for each in rigs_made:
        each.runner.close()
    deadline = time.monotonic() + WAIT
    for _, pid in pids:
        while rigs.alive(pid):
            assert time.monotonic() < deadline, "a worker process is still running"
            time.sleep(0.02)


@pytest.fixture
def data(tmp_path):
    return tmp_path / "data"


@pytest.fixture
def project(data):
    return data / "giulio" / "Graphene"


@pytest.fixture
def runs(project):
    a = make_run(
        project,
        "run-a",
        sweep(4, scale=2.0),
        FET,
        run="a",
        name="Sweep A",
        sample="chip 4",
    )
    b = make_run(
        project,
        "run-b",
        sweep(4, scale=4.0),
        FET,
        run="b",
        name="Sweep B",
        sample="chip 4",
    )
    return a, b


def run_to_the_end(rig, ref, folders, params=None, **kwargs):
    analyses.run_analysis(rig.runner, ref, folders, params, **kwargs)
    return rig.finish()


# --- a run that works -------------------------------------------------------------


def test_the_analysis_runs_and_leaves_a_record_whose_source_is_the_runs(
    rig, runs, project
):
    a, b = runs
    r = rig()
    result = run_to_the_end(r, MEAN, [a, b])
    assert result.state is RunState.DONE and result.safe and result.error is None
    folder = result.folder
    assert folder.parent == project and folder not in (a, b)

    record = read_record(folder)
    raw = record.raw
    assert raw["format"] == 3 and raw["state"] == "done" and raw["error"] is None
    assert raw["made_by"]["kind"] == "analysis"
    assert (raw["made_by"]["plugin"], raw["made_by"]["entry"]) == (
        "means",
        "means:mean",
    )
    assert raw["made_by"]["name"] == {"en": "Mean current", "it": "Corrente media"}
    assert raw["made_by"]["sdk"]
    assert raw["user"] == {"folder": "giulio", "name": "Giulio"}
    assert raw["project"] == "Graphene"
    assert isinstance(record.source, Inputs) and "bench" not in raw["source"]
    assert [(i.run, i.name, i.folder, i.columns) for i in record.source.items] == [
        ("a", "Sweep A", "run-a", {"vg": "vg", "ids": "ids"}),
        ("b", "Sweep B", "run-b", {"vg": "vg", "ids": "ids"}),
    ]
    assert record.kind == "analysis" and not record.simulated and record.safe is None


def test_the_points_log_and_columns_are_written_as_for_a_run(rig, runs):
    r = rig()
    result = run_to_the_end(r, MEAN, list(runs), {"scale": 10.0})
    stored = table.open_run(result.folder)
    rows = stored.table().to_pylist()
    assert [row["run"] for row in rows] == ["Sweep A", "Sweep B"]
    assert [row["mean"] for row in rows] == [pytest.approx(30.0), pytest.approx(60.0)]
    assert [row["sample"] for row in rows] == ["chip 4", "chip 4"]
    assert stored.record["points"] == 2
    assert [c["name"] for c in stored.record["columns"]] == [
        "run",
        "sample",
        "mean",
        "vds",
        "elapsed",
    ]
    assert stored.record["plots"] == [["run", "mean"]]
    assert {p["name"]: p["value"] for p in stored.record["parameters"]}["scale"] == 10.0
    texts = [line["message"] for line in stored.log()]
    assert "2 runs read" in texts and "State: done" in texts
    assert [p["mean"] for p in r.points()] == [
        pytest.approx(30.0),
        pytest.approx(60.0),
    ]  # the events too
    assert not (result.folder / "points.jsonl").exists()  # sealed


def test_the_result_is_named_after_the_analysis_and_lands_with_the_first_run(
    rig, runs, project
):
    r = rig()
    result = run_to_the_end(r, MEAN, list(runs))
    raw = read_record(result.folder).raw
    assert raw["name"] == "Mean current · 2 runs"
    assert raw["sample"] == "chip 4"  # both runs share it
    assert result.folder.name.startswith(("2026", "20"))  # dated like a run
    assert "mean-current" in result.folder.name


def test_one_run_names_the_result_after_the_run_and_a_name_can_be_given(rig, runs):
    a, b = runs
    r = rig()
    one = run_to_the_end(r, MEAN, [a])
    assert read_record(one.folder).raw["name"] == "Mean current · Sweep A"
    r2 = rig()
    named = run_to_the_end(r2, MEAN, [a], name="My fit")
    assert read_record(named.folder).raw["name"] == "My fit"


def test_the_result_records_the_parts_of_its_name_beside_the_english_one(rig, runs):
    a, b = runs
    both = read_record(run_to_the_end(rig(), MEAN, [a, b]).folder).raw
    assert both["name"] == "Mean current · 2 runs"
    assert both["name_parts"] == {
        "analysis": "means:mean",
        "name": {"en": "Mean current", "it": "Corrente media"},
        "runs": 2,
    }
    one = read_record(run_to_the_end(rig(), MEAN, [a]).folder).raw
    assert one["name"] == "Mean current · Sweep A"
    assert one["name_parts"] == {
        "analysis": "means:mean",
        "name": {"en": "Mean current", "it": "Corrente media"},
        "runs": 1,
        "label": "Sweep A",
    }


def test_a_name_given_has_no_parts(rig, runs):
    named = run_to_the_end(rig(), MEAN, [runs[0]], name="My fit")
    assert "name_parts" not in read_record(named.folder).raw


def test_runs_of_two_samples_leave_the_sample_empty(rig, project):
    a = make_run(project, "run-a", sweep(), FET, run="a", sample="one")
    b = make_run(project, "run-b", sweep(), FET, run="b", sample="two")
    r = rig()
    result = run_to_the_end(r, MEAN, [a, b])
    assert read_record(result.folder).raw["sample"] == ""


def test_the_result_is_a_run_like_any_other_for_the_listings(rig, runs, data):
    r = rig()
    result = run_to_the_end(r, MEAN, list(runs))
    found = DataFolder(data).runs(data / "giulio")
    assert len(found) == 3
    mine = next(s for s in found if s.folder == result.folder)
    assert mine.run == result.run and mine.state == "done" and mine.points == 2
    assert mine.simulated is False and mine.safe is None
    assert mine.experiment == {"en": "Mean current", "it": "Corrente media"}


def test_nothing_is_asked_of_any_instrument_and_the_runs_are_left_as_they_were(
    rig, runs
):
    before = {p.name: p.read_bytes() for r in runs for p in r.iterdir()}
    r = rig()
    result = run_to_the_end(r, MEAN, list(runs))
    assert result.safe and result.not_safe == () and result.started
    assert {name for name, _ in r.pids} == {"experiment"}  # no driver process
    assert {p.name: p.read_bytes() for a in runs for p in a.iterdir()} == before
    kinds = {e.kind for e in r.events}
    assert "instrument" not in kinds and "kept" not in kinds


def test_the_events_say_the_run_started_and_ended(rig, runs):
    r = rig()
    result = run_to_the_end(r, MEAN, list(runs))
    # the result is known before the last events are delivered: wait for the ending's own
    assert r.wait_for(
        lambda events: any(
            e.kind == "run" and e.data["state"] == "done" for e in events
        )
    )
    states = [e.data["state"] for e in r.events if e.kind == "run"]
    assert "running" in states and states[-1] == "done"
    assert all(e.run == result.run for e in r.events if e.kind in ("run", "points"))


# --- a run that does not --------------------------------------------------------


def test_an_analysis_that_raises_leaves_a_failed_record_with_a_readable_error(
    rig, runs
):
    r = rig()
    result = run_to_the_end(r, "means:means:breaks", list(runs))
    assert result.state is RunState.FAILED
    assert "RuntimeError: the analysis broke" in result.error
    assert "means.py" in result.error  # where, as for an experiment
    raw = read_record(result.folder).raw
    assert raw["state"] == "failed" and "the analysis broke" in raw["error"]
    stored = table.open_run(result.folder)
    assert stored.table().num_rows == 1  # the point before the error is kept
    errors = [line for line in stored.log() if line["level"] == "error"]
    assert errors and "the analysis broke" in errors[0]["message"]
    assert isinstance(read_record(result.folder).source, Inputs)


def test_an_analysis_whose_process_dies_ends_failed_and_leaves_no_worker(rig, runs):
    r = rig()
    result = run_to_the_end(r, "means:means:crashes", list(runs))
    assert result.state is RunState.FAILED
    assert "ended unexpectedly" in result.error and "exit code 3" in result.error
    assert read_record(result.folder).raw["state"] == "failed"
    # the fixture checks that no worker process is left


def test_stop_ends_a_slow_analysis_aborted_with_what_it_had(rig, runs):
    r = rig()
    analyses.run_analysis(r.runner, "means:means:slow", list(runs))
    assert r.wait_for(lambda events: any(e.kind == "points" for e in events))
    assert r.runner.stop() is True
    result = r.finish()
    assert result.state is RunState.ABORTED and result.safe
    stored = table.open_run(result.folder)
    assert stored.record["state"] == "aborted"
    assert 1 <= stored.table().num_rows < 10_000
    assert r.runner.stop() is False


def test_closing_the_runner_stops_a_running_analysis_and_leaves_no_worker(rig, runs):
    r = rig()
    analyses.run_analysis(r.runner, "means:means:slow", list(runs))
    assert r.wait_for(lambda events: any(e.kind == "points" for e in events))
    r.runner.close()
    result = r.runner.wait(0)
    assert result is not None and result.state is RunState.ABORTED


def test_a_second_analysis_while_one_runs_is_refused(rig, runs):
    r = rig()
    analyses.run_analysis(r.runner, "means:means:slow", list(runs))
    assert r.wait_for(lambda events: any(e.kind == "points" for e in events))
    with pytest.raises(Refused, match="one run at a time"):
        analyses.run_analysis(r.runner, MEAN, list(runs))
    r.runner.stop()
    r.finish()


def test_an_analysis_that_does_not_fit_the_runs_is_refused_and_writes_nothing(
    rig, project
):
    a = make_run(project, "run-a", [{"x": 1.0}], {"x": "ohm"}, run="a")
    r = rig()
    with pytest.raises(
        Refused, match="Mean current needs a column 'vg' in V in every run"
    ):
        analyses.run_analysis(r.runner, MEAN, [a])
    assert sorted(p.name for p in project.iterdir()) == ["run-a"]
    assert r.pids == []  # no worker was started


def test_an_unknown_analysis_is_refused_with_the_ones_there_are(rig, runs):
    r = rig()
    with pytest.raises(Refused, match="no analysis entry .nothing."):
        analyses.run_analysis(r.runner, "means:nothing", list(runs))
    with pytest.raises(Refused, match="no plugin named nope"):
        analyses.run_analysis(r.runner, "nope", list(runs))


def test_a_bad_form_value_is_refused_before_a_worker_starts(rig, runs):
    r = rig()
    with pytest.raises(Refused, match="scale"):
        analyses.run_analysis(r.runner, MEAN, list(runs), {"scale": -1.0})
    assert r.pids == []


def test_a_bad_mapping_is_refused(rig, runs):
    r = rig()
    with pytest.raises(Refused, match="no input column 'zz'"):
        analyses.run_analysis(r.runner, MEAN, list(runs), mapping={"zz": "vg"})
    with pytest.raises(
        Refused, match="column 'elapsed' is in s, but the analysis needs A"
    ):
        analyses.run_analysis(r.runner, MEAN, list(runs), mapping={"ids": "elapsed"})


def test_the_runner_can_run_an_experiment_again_after_an_analysis(rig, runs):
    # the analysis leaves the runner free: a second analysis starts at once
    r = rig()
    first = run_to_the_end(r, MEAN, list(runs))
    analyses.run_analysis(r.runner, MEAN, list(runs))
    second = r.finish()
    assert first.run != second.run and second.state is RunState.DONE


# --- what is remembered ------------------------------------------------------------


def test_the_sample_fields_and_the_columns_are_remembered_and_filled_next_time(
    rig, runs, data
):
    user = data / "giulio"
    r = rig()
    run_to_the_end(r, MEAN, list(runs), {"length": 2e-5}, user_folder=user)
    assert samples.remembered(user, "chip 4") == {"length": 2e-5}
    exp = "transfer-curve:transfer_curve:transfer_curve"
    assert samples.last_mapping(user, exp, MEAN) == {"vg": "vg", "ids": "ids"}

    r2 = rig()
    second = run_to_the_end(r2, MEAN, [runs[0]], user_folder=user)  # no length given
    values = {
        p["name"]: p["value"] for p in read_record(second.folder).raw["parameters"]
    }
    assert values["length"] == 2e-5  # filled from what the sample remembers
    # a field given again replaces what was kept
    r3 = rig()
    run_to_the_end(r3, MEAN, [runs[0]], {"length": 3e-5}, user_folder=user)
    assert samples.remembered(user, "chip 4") == {"length": 3e-5}


LENGTHS = "means:means:lengths"


def two_samples(project):
    return [
        make_run(project, f"s{i}", sweep(3), FET, run=f"s{i}", name=name, sample=sample)
        for i, (name, sample) in enumerate(
            [("Run 1", "chip 4"), ("Run 2", "chip 5"), ("Run 3", "chip 4")]
        )
    ]


def test_each_run_is_analysed_with_the_field_of_its_own_sample(rig, project, data):
    runs = two_samples(project)
    user = data / "giulio"
    r = rig()
    values = {"chip 4": {"length": 2e-5}, "chip 5": {"length": 3e-5}}
    result = run_to_the_end(r, LENGTHS, runs, user_folder=user, sample_values=values)
    assert result.state == RunState.DONE, result.error
    assert {p["run"]: p["length"] for p in r.points()} == {
        "Run 1": 2e-5,
        "Run 3": 2e-5,
        "Run 2": 3e-5,
    }
    assert samples.remembered(user, "chip 4") == {"length": 2e-5}
    assert samples.remembered(user, "chip 5") == {"length": 3e-5}
    record = read_record(result.folder).raw
    shown = {p["name"]: p["value"] for p in record["parameters"]}
    assert shown["length"] is None  # the samples differ: no one value to show


def test_the_record_keeps_what_each_sample_had_when_they_differ(rig, project, data):
    runs = two_samples(project)
    r = rig()
    values = {"chip 4": {"length": 2e-5}, "chip 5": {"length": 3e-5}}
    result = run_to_the_end(
        r, LENGTHS, runs, user_folder=data / "giulio", sample_values=values
    )
    assert result.state == RunState.DONE, result.error
    (row,) = [
        p for p in read_record(result.folder).raw["parameters"] if p["name"] == "length"
    ]
    assert row["value"] is None
    assert row["by_sample"] == {"chip 4": 2e-5, "chip 5": 3e-5}


def test_a_field_left_empty_has_no_per_sample_values(rig, project, data):
    runs = two_samples(project)
    r = rig()
    result = run_to_the_end(r, LENGTHS, runs, user_folder=data / "giulio")
    assert result.state == RunState.DONE, result.error
    (row,) = [
        p for p in read_record(result.folder).raw["parameters"] if p["name"] == "length"
    ]
    assert row["value"] is None
    assert "by_sample" not in row


def test_samples_that_agree_record_one_value_and_no_per_sample_values(
    rig, project, data
):
    runs = two_samples(project)
    r = rig()
    values = {"chip 4": {"length": 2e-5}, "chip 5": {"length": 2e-5}}
    result = run_to_the_end(
        r, LENGTHS, runs, user_folder=data / "giulio", sample_values=values
    )
    (row,) = [
        p for p in read_record(result.folder).raw["parameters"] if p["name"] == "length"
    ]
    assert row["value"] == 2e-5
    assert "by_sample" not in row


def test_a_sample_without_a_value_takes_what_it_remembers(rig, project, data):
    runs = two_samples(project)
    user = data / "giulio"
    samples.remember(user, "chip 5", {"length": 7e-5})
    r = rig()
    run_to_the_end(r, LENGTHS, runs, user_folder=user)
    assert {p["run"]: p["length"] for p in r.points()} == {
        "Run 1": -1.0,  # chip 4 has none
        "Run 3": -1.0,
        "Run 2": 7e-5,
    }


def test_a_form_value_without_a_sample_is_every_sample_s_own(rig, project, data):
    runs = two_samples(project)
    r = rig()
    run_to_the_end(
        r, LENGTHS, runs, {"length": 1e-5}, user_folder=data / "giulio",
        sample_values={"chip 5": {"length": 4e-5}},
    )  # fmt: skip
    assert {p["run"]: p["length"] for p in r.points()} == {
        "Run 1": 1e-5,
        "Run 3": 1e-5,
        "Run 2": 4e-5,
    }


def test_without_a_user_folder_nothing_is_remembered_or_filled(rig, runs, data):
    r = rig()
    run_to_the_end(r, MEAN, list(runs), {"length": 2e-5})
    assert not (data / "giulio" / "samples.json").exists()


def test_a_run_that_is_refused_remembers_nothing(rig, runs, data):
    user = data / "giulio"
    r = rig()
    with pytest.raises(Refused):
        analyses.run_analysis(
            r.runner, MEAN, list(runs), {"scale": -1.0, "length": 1.0}, user_folder=user
        )
    assert not (user / "samples.json").exists()


def test_the_record_json_is_plain_json(rig, runs):
    r = rig()
    result = run_to_the_end(r, MEAN, list(runs))
    json.loads((result.folder / "run.json").read_text(encoding="utf-8"))


def test_a_folder_that_is_not_a_run_is_refused_in_a_sentence(rig, tmp_path):
    r = rig()
    with pytest.raises(Refused, match="is not a run: it has no run.json"):
        analyses.run_analysis(r.runner, MEAN, [tmp_path])
    assert r.pids == []


# --- big inputs ---------------------------------------------------------------------


def test_a_run_of_100_000_points_in_3_columns_reaches_a_real_worker_in_under_2_s(
    rig, project
):
    rows = [
        {"vg": i * 1e-3, "ids": 1e-6 * (i % 50), "vds": 0.1} for i in range(100_000)
    ]
    big = make_run(project, "big", rows, {"vg": "V", "ids": "A", "vds": "V"}, run="big")
    r = rig()
    start = time.perf_counter()
    analyses.run_analysis(r.runner, MEAN, [big])  # returns when the worker has started
    elapsed = time.perf_counter() - start
    assert elapsed < 2.0, f"{elapsed:.2f} s to start"
    result = r.finish()
    assert result.state is RunState.DONE, result.error
    (row,) = table.open_run(result.folder).table().to_pylist()
    assert row["mean"] == pytest.approx(
        sum(1e-6 * (i % 50) for i in range(100_000)) / 1e5
    )
    assert row["vds"] == pytest.approx(0.1)


def test_start_has_a_timeout_of_its_own(rig, monkeypatch, runs):
    asked = {}
    real = WorkerProcess.request

    def recording(self, method, /, timeout=30.0, **params):
        asked[method] = timeout
        return real(self, method, timeout=timeout, **params)

    monkeypatch.setattr(WorkerProcess, "request", recording)
    r = rig()
    r.runner._settings = RunSettings(
        env=support.ENV, stop_grace=2.0, hello_timeout=20.0, start_timeout=77.0
    )
    run_to_the_end(r, MEAN, list(runs))
    assert asked["start"] == 77.0


def test_a_failed_analysis_names_its_file_and_line_without_the_path(rig, runs):
    r = rig()
    result = run_to_the_end(r, "means:means:breaks", list(runs))
    assert result.state is RunState.FAILED
    assert "means.py, line " in result.error
    assert "/" not in result.error and "\\" not in result.error


def test_a_crashed_analysis_says_analysis_not_experiment(rig, runs):
    r = rig()
    result = run_to_the_end(r, "means:means:crashes", list(runs))
    assert "The analysis's process ended unexpectedly" in result.error
    assert "experiment" not in result.error
