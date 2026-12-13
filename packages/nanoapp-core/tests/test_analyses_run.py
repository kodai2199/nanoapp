"""M8 4a: an analysis run end to end through a real worker process, no bench."""

import time

import pytest

from nanoapp_core import analyses, samples, table
from nanoapp_core.datafolder import DataFolder
from nanoapp_core.record import RECORD_FORMAT, Inputs, read_record
from nanoapp_core.errors import Refused
from nanoapp_core.problems import reason_text
from nanoapp_core.runstate import RunState

from core_support.analyses import make_run, sweep

from core_support.analyses_run import FET, MEAN


def run_to_the_end(rig, ref, folders, params=None, **kwargs):
    analyses.run_analysis(rig.runner, ref, folders, params, **kwargs)
    return rig.finish()


# --- a run that works -------------------------------------------------------------


def test_the_analysis_runs_and_leaves_a_record_whose_source_is_the_runs(
    rig, runs, project, data
):
    a, b = runs
    before = {p.name: p.read_bytes() for d in runs for p in d.iterdir()}
    r = rig()
    result = run_to_the_end(r, MEAN, [a, b], {"scale": 10.0})
    assert result.state == RunState.DONE and result.safe and result.error is None
    assert result.not_safe == () and result.started
    folder = result.folder
    assert folder.parent == project and folder not in (a, b)
    assert "mean-current" in folder.name
    record = read_record(folder)
    raw = record.raw
    assert raw["format"] == RECORD_FORMAT and raw["state"] == "done"
    assert raw["error"] is None
    assert raw["made_by"]["kind"] == "analysis"
    assert (raw["made_by"]["plugin"], raw["made_by"]["entry"]) == (
        "means",
        "means:mean",
    )
    assert raw["made_by"]["name"] == {"en": "Mean current", "it": "Corrente media"}
    assert raw["made_by"]["sdk"]
    assert raw["user"] == {"folder": "giulio", "name": "Giulio"}
    assert raw["project"] == "Graphene"
    assert raw["name"] == "Mean current · 2 runs" and raw["sample"] == "chip 4"
    assert raw["name_parts"] == {
        "analysis": "means:mean",
        "name": {"en": "Mean current", "it": "Corrente media"},
        "runs": 2,
    }
    assert isinstance(record.source, Inputs) and "bench" not in raw["source"]
    assert [(i.run, i.name, i.folder, i.columns) for i in record.source.items] == [
        ("a", "Sweep A", "run-a", {"vg": "vg", "ids": "ids"}),
        ("b", "Sweep B", "run-b", {"vg": "vg", "ids": "ids"}),
    ]
    assert record.kind == "analysis" and not record.simulated and record.safe is None

    stored = table.open_run(folder)
    rows = stored.table().to_pylist()
    assert [row["run"] for row in rows] == ["Sweep A", "Sweep B"]
    assert [row["mean"] for row in rows] == [pytest.approx(30.0), pytest.approx(60.0)]
    assert [row["sample"] for row in rows] == ["chip 4", "chip 4"]
    assert stored.record["points"] == 2
    columns = [c["name"] for c in stored.record["columns"]]
    assert columns == ["run", "sample", "mean", "vds", "elapsed"]
    assert stored.record["plots"] == [["run", "mean"]]
    assert {p["name"]: p["value"] for p in stored.record["parameters"]}["scale"] == 10.0
    texts = [line["message"] for line in stored.log()]
    assert "2 runs read" in texts and "State: done" in texts
    assert not (folder / "points.jsonl").exists()  # sealed

    # a run like any other for the listings; nothing asked of an instrument
    mine = next(s for s in DataFolder(data).runs(data / "giulio") if s.folder == folder)
    assert mine.run == result.run and mine.state == "done" and mine.points == 2
    assert not mine.simulated and mine.safe is None
    assert mine.experiment == {"en": "Mean current", "it": "Corrente media"}
    assert {name for name, _ in r.pids} == {"experiment"}  # no driver process
    assert {p.name: p.read_bytes() for d in runs for p in d.iterdir()} == before
    assert not {e.kind for e in r.events} & {"instrument", "kept"}
    assert r.wait_for(
        lambda events: any(
            e.kind == "run" and e.data["state"] == "done" for e in events
        )
    )
    states = [e.data["state"] for e in r.events if e.kind == "run"]
    assert "running" in states and states[-1] == "done"


def test_one_run_names_the_result_after_the_run_and_a_name_can_be_given(rig, runs):
    a, b = runs
    one = read_record(run_to_the_end(rig(), MEAN, [a]).folder).raw
    assert one["name"] == "Mean current · Sweep A"
    assert one["name_parts"] == {
        "analysis": "means:mean",
        "name": {"en": "Mean current", "it": "Corrente media"},
        "runs": 1,
        "label": "Sweep A",
    }
    named = read_record(run_to_the_end(rig(), MEAN, [a], name="My fit").folder).raw
    assert named["name"] == "My fit" and "name_parts" not in named


def test_runs_of_two_samples_leave_the_sample_empty(rig, project):
    a = make_run(project, "run-a", sweep(), FET, run="a", sample="one")
    b = make_run(project, "run-b", sweep(), FET, run="b", sample="two")
    r = rig()
    result = run_to_the_end(r, MEAN, [a, b])
    assert read_record(result.folder).raw["sample"] == ""


# --- a run that does not --------------------------------------------------------


def test_an_analysis_that_raises_leaves_a_failed_record_with_a_readable_error(
    rig, runs
):
    r = rig()
    result = run_to_the_end(r, "means:means:breaks", list(runs))
    assert result.state is RunState.FAILED
    assert "RuntimeError: the analysis broke" in result.error
    assert "means.py, line " in result.error  # where, as for an experiment
    assert "/" not in result.error and "\\" not in result.error  # no path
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
    assert "ended unexpectedly" in reason_text(result.error)
    assert "exit code 3" in reason_text(result.error)
    assert "experiment" not in reason_text(result.error)
    assert read_record(result.folder).raw["state"] == "failed"
    # the fixture checks that no worker process is left


def test_stop_ends_a_slow_analysis_stopped_with_what_it_had(rig, runs):
    r = rig()
    analyses.run_analysis(r.runner, "means:means:slow", list(runs))
    assert r.wait_for(lambda events: any(e.kind == "points" for e in events))
    assert r.runner.stop() is True
    result = r.finish()
    assert result.state is RunState.STOPPED and result.safe
    stored = table.open_run(result.folder)
    assert stored.record["state"] == "stopped"
    assert 1 <= stored.table().num_rows < 10_000
    assert r.runner.stop() is False


def test_closing_the_runner_stops_a_running_analysis_and_leaves_no_worker(rig, runs):
    r = rig()
    analyses.run_analysis(r.runner, "means:means:slow", list(runs))
    assert r.wait_for(lambda events: any(e.kind == "points" for e in events))
    r.runner.close()
    result = r.runner.wait(0)
    assert result is not None and result.state is RunState.STOPPED


def test_a_second_analysis_while_one_runs_is_refused(rig, runs):
    r = rig()
    analyses.run_analysis(r.runner, "means:means:slow", list(runs))
    assert r.wait_for(lambda events: any(e.kind == "points" for e in events))
    with pytest.raises(Refused) as refused:
        analyses.run_analysis(r.runner, MEAN, list(runs))
    assert refused.value.problem.code == "run-active"
    r.runner.stop()
    r.finish()


def test_an_analysis_that_does_not_fit_the_runs_is_refused_and_writes_nothing(
    rig, project
):
    a = make_run(project, "run-a", [{"x": 1.0}], {"x": "ohm"}, run="a")
    r = rig()
    with pytest.raises(Refused, match="No run has a column “vg” in V"):
        analyses.run_analysis(r.runner, MEAN, [a])
    assert sorted(p.name for p in project.iterdir()) == ["run-a"]
    assert r.pids == []  # no worker was started


def test_an_unknown_analysis_is_refused_with_the_ones_there_are(rig, runs):
    r = rig()
    with pytest.raises(Refused, match="has no analysis entry"):
        analyses.run_analysis(r.runner, "means:nothing", list(runs))
    with pytest.raises(Refused, match="no plugin named “nope”"):
        analyses.run_analysis(r.runner, "nope", list(runs))


def test_a_bad_form_value_is_refused_before_a_worker_starts(rig, runs):
    r = rig()
    with pytest.raises(Refused, match="scale"):
        analyses.run_analysis(r.runner, MEAN, list(runs), {"scale": -1.0})
    assert r.pids == []


def test_a_bad_mapping_is_refused(rig, runs):
    r = rig()
    with pytest.raises(Refused, match="has no input “zz”"):
        analyses.run_analysis(r.runner, MEAN, list(runs), mapping={"zz": "vg"})
    with pytest.raises(
        Refused, match="the column “elapsed” is in s, but the analysis needs A"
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
    (row,) = [p for p in record["parameters"] if p["name"] == "length"]
    assert row["value"] is None  # the samples differ: no one value to show
    assert row["by_sample"] == {"chip 4": 2e-5, "chip 5": 3e-5}


@pytest.mark.parametrize(
    "values, value",
    [
        (None, None),  # a field left empty
        ({"chip 4": {"length": 2e-5}, "chip 5": {"length": 2e-5}}, 2e-5),  # they agree
    ],
)
def test_samples_that_agree_record_one_value_and_none_no_per_sample_values(
    rig, project, data, values, value
):
    result = run_to_the_end(
        rig(),
        LENGTHS,
        two_samples(project),
        user_folder=data / "giulio",
        sample_values=values,
    )
    assert result.state == RunState.DONE, result.error
    (row,) = [
        p for p in read_record(result.folder).raw["parameters"] if p["name"] == "length"
    ]
    assert row["value"] == value and "by_sample" not in row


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
