"""The Run bridge's form: what is typed, kept and checked (M6 step 8a)."""

import threading
from pathlib import Path

import pytest
from nanoapp_core.errors import Refused, RunRefused, StoppedBeforeStart
from nanoapp_core.runcontrol import Request

from tests.bridges_support import until
from tests.run_support import (
    RunSet,
    collect_refusals,
    project_folder,
    open_project,
    record_run,
)
from tools.fakes.run import make_offer, make_view
from nanoapp_sdk.problem import Problem

pytest_plugins = ("tests.bridges_support", "tests.run_support")

REF = "plug:mod:exp"


def form(rs: RunSet, ref: str = REF) -> None:
    """Open the experiment's page and wait for its first check."""
    open_project(rs)
    rs.experiments.open(ref)
    until(lambda: rs.run.folderName, what="the first check")


def last_request(rs: RunSet) -> Request:
    return rs.controls.control.called("check")[-1][0]


def test_the_form_starts_from_the_declared_defaults(run_set: RunSet) -> None:
    form(run_set)
    run = run_set.run
    assert run.values == {"vds": "0.1", "n": "3", "mode": "a", "fast": False, "tag": ""}
    assert (run.name, run.sample, run.notes) == ("", "", "")
    assert run.canStart and run.blocker == {} and run.problems == {} and not run.locked
    assert run.usedRoles == ["gate", "drain"]


def test_the_experiment_describes_its_parameters_roles_and_plots(
    run_set: RunSet,
) -> None:
    form(run_set)
    experiment = run_set.run.experiment
    assert experiment["ref"] == REF and experiment["name"] == "Transfer curve"
    assert experiment["plugin"] == "plug"
    # the roles keep their name and kind and gain the M6.4 keys (test_bridges_run_roles.py)
    assert [(r["name"], r["kind"]) for r in experiment["roles"]] == [
        ("gate", "SourceMeter"),
        ("drain", "SourceMeter"),
    ]
    (plot,) = experiment["plots"]
    assert (plot["kind"], plot["x"], plot["y"], plot["ys"]) == (
        "lines",
        "vg",
        "ids",
        ["ids"],
    )
    by_name = {p["name"]: p for p in experiment["parameters"]}
    assert [by_name[n]["kind"] for n in ("vds", "n", "mode", "fast", "tag")] == [
        "number",
        "integer",
        "choice",
        "switch",
        "text",
    ]
    assert (
        by_name["vds"]["unit"] == "V"
        and by_name["vds"]["min"] == -1.0
        and by_name["vds"]["max"] == 1.0
    )
    assert by_name["vds"]["default"] == "0.1" and by_name["mode"]["choices"] == [
        "a",
        "b",
    ]
    assert by_name["fast"]["default"] is False


def test_no_experiment_means_an_empty_form(run_set: RunSet) -> None:
    open_project(run_set)
    assert (
        run_set.run.experiment == {}
        and run_set.run.values == {}
        and not run_set.run.canStart
    )
    seen = collect_refusals(run_set.run.refusedProblem)
    run_set.run.setValue("vds", "1")
    run_set.run.start()
    assert seen == [
        ("setValue", "no-experiment", {}),
        ("start", "no-experiment", {}),
    ]


def test_it_starts_from_the_projects_last_values_and_sample(run_set: RunSet) -> None:
    open_project(run_set)
    folder = project_folder(run_set)
    record_run(
        folder / "a",
        "Transfer curve",
        "2026-05-01T10:00:00+02:00",
        {"vds": 0.5, "n": 7},
        "old",
        units={"vds": "V"},
    )
    record_run(
        folder / "b",
        "Other",
        "2026-05-02T10:00:00+02:00",
        {"vds": 0.9},
        "newest sample",
    )
    run_set.experiments.open(REF)
    until(lambda: run_set.run.sample == "newest sample", what="the last parameters")
    assert run_set.run.values["vds"] == "0.5" and run_set.run.values["n"] == "7"
    assert (
        run_set.run.values["mode"] == "a"
        and run_set.run.name == ""
        and run_set.run.notes == ""
    )


def test_every_change_reaches_the_control_check_with_the_request(
    run_set: RunSet,
) -> None:
    form(run_set)
    run = run_set.run
    run.setValue("vds", "0.25")
    run.setValue("fast", True)
    run.setName("curve")
    run.setSample("S1")
    run.setNotes("n1")
    until(lambda: run.folderName == "run-curve", what="the check")
    assert last_request(run_set) == Request(
        REF,
        {"vds": "0.25", "n": "3", "mode": "a", "fast": True, "tag": ""},
        "curve",
        "S1",
        "n1",
    )
    assert run.values["vds"] == "0.25" and run.values["fast"] is True
    assert (run.name, run.sample, run.notes) == ("curve", "S1", "n1")


def test_typing_reads_no_file_on_the_window_thread_and_is_coalesced(
    run_set: RunSet,
) -> None:
    form(run_set)
    control = run_set.controls.control
    main = threading.current_thread().name
    before = len(control.called("check"))
    for i in range(200):
        run_set.run.setValue("vds", f"0.{i}")
    until(
        lambda: (
            control.called("check") and last_request(run_set).values["vds"] == "0.199"
        ),
        what="the last check",
    )
    assert control.threads["check"] != main and control.threads["folder_name"] != main
    assert len(control.called("check")) - before < 20


def test_each_experiment_keeps_its_form_while_the_project_is_open(
    run_set: RunSet,
) -> None:
    run_set.controls.setup = lambda control: setattr(
        control,
        "offer_list",
        [make_offer("Alpha", "p", "m:a"), make_offer("Beta", "p", "m:b")],
    )
    open_project(run_set)
    run_set.experiments.open("p:m:a")
    run_set.run.setValue("vds", "0.4")
    run_set.run.setName("alpha run")
    run_set.experiments.open("p:m:b")
    assert run_set.run.values["vds"] == "0.1" and run_set.run.name == ""
    run_set.experiments.open("p:m:a")
    assert run_set.run.values["vds"] == "0.4" and run_set.run.name == "alpha run"
    run_set.base.shell.leaveProject()
    # the instruments close first (the offers go), the project changes after it
    until(lambda: run_set.base.shell.project == "", what="the project left")
    assert not run_set.experiments.offers
    assert (
        run_set.run.experiment == {}
        and run_set.run.values == {}
        and run_set.run.name == ""
    )
    open_project(run_set)
    run_set.experiments.open("p:m:a")
    assert run_set.run.values["vds"] == "0.1"


def test_defaults_puts_the_declared_defaults_back(run_set: RunSet) -> None:
    form(run_set)
    run_set.run.setValue("vds", "0.9")
    run_set.run.setValue("fast", True)
    run_set.run.defaults()
    assert run_set.run.values == {
        "vds": "0.1",
        "n": "3",
        "mode": "a",
        "fast": False,
        "tag": "",
    }


def test_a_value_for_no_parameter_is_refused(run_set: RunSet) -> None:
    form(run_set)
    seen = collect_refusals(run_set.run.refusedProblem)
    run_set.run.setValue("nope", "1")
    assert seen == [("setValue", "not-found", {"name": "nope"})]


def test_use_values_opens_that_experiment_with_them(run_set: RunSet) -> None:
    form(run_set)
    run_set.base.shell.setSection("runs")
    run_set.runs.parametersWanted.emit(
        REF,
        {
            "values": {"vds": 0.3, "n": 4, "junk": 1, "tag": None},
            "sample": "S9",
            "units": {"vds": "V"},
        },
    )
    assert run_set.base.shell.section == "experiments"
    assert run_set.run.values["vds"] == "0.3" and run_set.run.values["n"] == "4"
    assert run_set.run.values["tag"] == "" and "junk" not in run_set.run.values
    assert run_set.run.sample == "S9"
    seen = collect_refusals(run_set.run.refusedProblem)
    run_set.run.useParameters("nope:x", {"values": {}, "sample": ""})
    assert seen == [("useParameters", "unknown-experiment", {"experiment": "nope:x"})]


def test_start_reaches_the_control_in_a_job_with_the_form_as_text(
    run_set: RunSet,
) -> None:
    form(run_set)
    control = run_set.controls.control
    run_set.run.setValue("vds", "0.2")
    run_set.run.setName("go")
    until(lambda: run_set.run.folderName == "run-go", what="the check")
    gate = control.start_gate = threading.Event()
    run_set.run.start()
    assert run_set.run.view["busy"] and run_set.run.locked and not run_set.run.canStart
    until(lambda: control.called("start"), what="the start")
    assert control.called("start")[0][0] == Request(
        REF,
        {"vds": "0.2", "n": "3", "mode": "a", "fast": False, "tag": ""},
        "go",
        "",
        "",
    )
    assert control.threads["start"] != threading.current_thread().name
    seen = collect_refusals(run_set.run.refusedProblem)
    run_set.run.setValue("vds", "0.9")
    run_set.run.start()
    assert [s[:2] for s in seen] == [("setValue", "locked"), ("start", "run-active")]
    gate.set()
    until(lambda: not run_set.run.view["busy"], what="the start returned")
    assert not run_set.run.locked


def test_a_refused_start_is_a_code_with_structured_detail(run_set: RunSet) -> None:
    form(run_set)
    control = run_set.controls.control
    seen = collect_refusals(run_set.run.refusedProblem)
    cases = [
        (
            RunRefused(
                "no",
                (Problem("missing-role", {"role": "gate", "kind": "SourceMeter"}),),
            ),
            ("start", "missing-role", {"role": "gate", "kind": "SourceMeter"}),
        ),
        (
            RunRefused("no", (), {"n": Problem("not-an-integer")}),
            (
                "start",
                "field",
                {
                    "field": "n",
                    "problem": "not-an-integer",
                    "label": {"en": "n", "it": "n"},
                },
            ),
        ),
        (
            RunRefused("The run control closed."),
            ("start", "error", {"detail": "The run control closed."}),
        ),
        (
            Refused("The folder\nis full."),
            ("start", "error", {"detail": "The folder is full."}),
        ),
        (ValueError("odd"), ("start", "invalid-value", {"value": ""})),
    ]
    for error, expected in cases:
        control.refuse["start"] = error
        run_set.run.start()
        until(
            lambda: len(seen) == cases.index((error, expected)) + 1, what="the refusal"
        )
        assert seen[-1] == expected
        assert not run_set.run.locked and not run_set.run.view["busy"]


def _ran(run_set: RunSet, **typed: str) -> Request:
    """Fill the form (`typed`, name "go", sample "S", notes "N"), start, let the run end."""
    form(run_set)
    control = run_set.controls.control
    for name, value in typed.items():
        run_set.run.setValue(name, value)
    run_set.run.setName("go")
    run_set.run.setSample("S")
    run_set.run.setNotes("N")
    until(lambda: run_set.run.folderName == "run-go", what="the check")
    run_set.run.start()
    until(lambda: control.called("start"), what="the start")
    request = control.called("start")[0][0]
    control.show(
        state="done",
        run="r0",
        experiment=REF,
        request=request,
        started=1.0,
        busy=False,
        folder=Path("/data/r0"),
    )
    until(lambda: run_set.run.view["state"] == "done", what="the view")
    until(lambda: not run_set.run.locked, what="the unlock")
    return request


def test_after_a_run_the_form_shows_the_values_that_ran_and_start_runs_them_again(
    run_set: RunSet,
) -> None:
    request = _ran(run_set, vds="0.8", mode="b")
    run = run_set.run
    assert run.values == request.values and run.values["vds"] == "0.8"
    assert (run.name, run.sample, run.notes) == ("go", "S", "N")
    control = run_set.controls.control
    run.start()
    until(lambda: len(control.called("start")) == 2, what="the second start")
    assert control.called("start")[1][0] == request


def test_a_going_run_locks_the_form_and_notes_go_to_the_record(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    form(run_set)
    control = run_set.controls.control
    control.show(
        state="running", busy=True, run="r1", experiment="Transfer curve", started=5.0
    )
    until(lambda: run_set.run.locked, what="the lock")
    seen = collect_refusals(run_set.run.refusedProblem)
    run_set.run.setValue("vds", "0.9")
    run_set.run.setName("x")
    run_set.run.setSample("x")
    run_set.run.defaults()
    assert [s[:2] for s in seen] == [
        ("setValue", "locked"),
        ("setName", "locked"),
        ("setSample", "locked"),
        ("defaults", "locked"),
    ]
    run_set.run.setNotes("during")
    assert (
        control.called("set_notes") == [("during",)] and run_set.run.notes == "during"
    )
    over = {
        "state": "done",
        "run": "r1",
        "experiment": "Transfer curve",
        "folder": Path("/r1"),
    }
    control.show(**over, busy=False, started=5.0, exporting=True)
    until(lambda: not run_set.run.locked, what="the unlock")
    kept = []
    monkeypatch.setattr(run_set.runs.keeper, "keep", lambda *told: kept.append(told))
    run_set.run.setNotes("its exports still being written")
    assert kept == [(Path("/r1"), "its exports still being written")]
    control.show(**over, busy=False, started=5.0)
    until(lambda: not run_set.run.view["exporting"], what="the exports")
    run_set.run.setNotes("after")
    assert kept[-1] == (Path("/r1"), "after") and len(control.called("set_notes")) == 1
    run_set.run.setValue("vds", "0.3")
    run_set.run.setNotes("form only")
    assert len(kept) == 2 and run_set.run.notes == "form only"


def test_notes_typed_before_the_run_has_a_folder_or_after_its_record_closed_are_kept(
    run_set: RunSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    form(run_set)
    control, kept = run_set.controls.control, []
    monkeypatch.setattr(run_set.runs.keeper, "keep", lambda *told: kept.append(told))
    control.refuse["set_notes"] = Refused("no run has begun")
    control.show(state="starting", busy=True, started=5.0)
    until(lambda: run_set.run.locked, what="the lock")
    run_set.run.setNotes("typed early")
    assert kept == []
    control.show(state="running", busy=True, run="r1", started=5.0, folder=Path("/r1"))
    until(lambda: kept, what="the folder")
    assert kept == [(Path("/r1"), "typed early")]


@pytest.mark.parametrize("name", ["pause", "resume"])
def test_pause_and_resume_reach_the_control_and_a_refusal_is_a_code(
    run_set: RunSet, name: str
) -> None:
    form(run_set)
    control = run_set.controls.control
    getattr(run_set.run, name)()
    assert control.called(name) == [()]
    seen = collect_refusals(run_set.run.refusedProblem)
    control.refuse[name] = Refused("Not now.")
    getattr(run_set.run, name)()
    control.refuse[name] = RuntimeError("boom")
    getattr(run_set.run, name)()
    assert seen == [
        (name, "error", {"detail": "Not now."}),
        (name, "internal", {"detail": "boom"}),
    ]


def test_stop_reaches_the_control_and_says_when_there_was_nothing_to_stop(
    run_set: RunSet,
) -> None:
    form(run_set)
    control = run_set.controls.control
    seen = collect_refusals(run_set.run.refusedProblem)
    run_set.run.stop()
    assert control.called("stop") == [()] and not seen
    control.stop = lambda: False  # type: ignore[method-assign]
    run_set.run.stop()
    assert seen == [("stop", "no-run", {})]
    run_set.base.shell.leaveProject()
    until(lambda: run_set.run.experiment == {}, what="the project left")
    run_set.run.stop()
    run_set.run.pause()
    assert seen[1:] == [("stop", "no-run", {}), ("pause", "no-run", {})]
    _ = make_view


def test_notes_written_in_runs_reach_the_form_the_last_run_left(
    run_set: RunSet,
) -> None:
    _ran(run_set)
    run, folder = run_set.run, run_set.run.view["folder"]
    run_set.runs.noted.emit("/another/run", "not this one")
    assert run.notes == "N"
    run_set.runs.noted.emit(folder, "N, leaky gate")
    assert run.notes == "N, leaky gate"
    run.setValue("vds", "0.3")  # the form of the next run now: its notes are its own
    run_set.runs.noted.emit(folder, "changed again")
    assert run.notes == "N, leaky gate"


def test_a_start_that_was_stopped_says_so_in_both_languages(run_set: RunSet) -> None:
    form(run_set)
    seen: list = []
    run_set.run.refusedProblem.connect(lambda action, said: seen.append((action, said)))
    run_set.controls.control.refuse["start"] = StoppedBeforeStart("Stopped.")
    run_set.run.start()
    until(lambda: seen, what="the refusal")
    ((action, said),) = seen
    assert (action, said["code"]) == ("start", "run-not-begun")
    assert "stopped" in said["words"]["en"] and "fermata" in said["words"]["it"]


def test_a_run_moved_in_runs_is_told_to_the_control(run_set: RunSet) -> None:
    _ran(run_set)
    run_set.runs.moved.emit("/data/r0", "/data/named")
    assert run_set.control_calls("follow") == [(Path("/data/r0"), Path("/data/named"))]
