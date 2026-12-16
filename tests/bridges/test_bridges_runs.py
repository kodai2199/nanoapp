"""The Runs bridge's list: order, rows, outcomes, tags, filter and timing (M6 step 7a)."""

from __future__ import annotations

from pathlib import Path


from tests.runs_support import runs_module
from nanoapp_core.record import RECORD_FORMAT
from nanoapp_core.store import Store

from tests.bridges_support import until
from tests.runs_support import Offers, paths, quick_run, stamp

pytest_plugins = ("tests.bridges_support", "tests.runs_support")


def test_a_project_with_no_run_lists_nothing(rig) -> None:
    project = rig()
    project.settle()
    assert project.runs.rows == [] and project.runs.total == 0
    assert (
        project.runs.opened == {}
        and project.runs.plots == []
        and project.runs.log == []
    )


def test_the_runs_of_the_open_project_come_newest_first(rig) -> None:
    project = rig()
    project.run("a", started=stamp(0))
    project.run("b", started=stamp(5))
    project.run("c", started=stamp(3))
    project.reload()
    assert paths(project.runs.rows) == ["b", "c", "a"]
    assert project.runs.total == 3


def test_the_subprojects_are_not_listed_and_a_damaged_record_is_skipped(rig) -> None:
    project = rig()
    project.run("a")
    quick_run(project.project / "sub" / "deep", started=stamp(9))
    (project.project / "broken").mkdir()
    (project.project / "broken" / "run.json").write_text("{ not json", encoding="utf-8")
    project.reload()
    assert paths(project.runs.rows) == ["a"]
    assert project.runs.total == 1


def test_a_row_has_every_field(rig) -> None:
    project = rig()
    folder = project.run(
        "a",
        notes="first line\nsecond line",
        parameters=(("vds", 0.1, "V"), ("n", 3, None)),
        in_name=("vds", "n"),
    )
    project.reload()
    (row,) = project.runs.rows
    assert row["folder"] == str(folder) and row["project"] == "g"
    assert row["experiment"] == "Transfer curve" and row["kind"] == "experiment"
    assert row["name"] == "S12" and row["sample"] == "chip 4"
    assert row["parameters"] == "vds = 0.1 V, n = 3"
    assert row["values"] == [
        {"name": "vds", "value": "0.1", "unit": "V"},
        {"name": "n", "value": "3", "unit": ""},
    ]
    assert row["duration"] == "01:04" and row["outcome"] == "done"
    assert row["notes"] == "first line" and row["notesAll"] == "first line\nsecond line"


def test_a_row_carries_the_series_its_run_was_made_in(rig) -> None:
    project = rig()
    block = {
        "id": "2026-12-09T15-02-11",
        "step": 3,
        "of": 30,
        "value": {"name": "temperature", "unit": "K", "set": 80.0},
    }
    project.run("a", started=stamp(0), series=block)
    project.run("b", started=stamp(5))
    project.reload()
    by = {Path(row["folder"]).name: row for row in project.runs.rows}
    assert by["a"]["series"] == block
    assert by["b"]["series"] == {}


def test_a_long_run_shows_hours_and_an_unknown_end_shows_nothing(rig) -> None:
    project = rig()
    project.run("long", started=stamp(0), ended="2026-05-01T12:03:09.000+00:00")
    project.run("open", started=stamp(5), ended=None, state="running")
    project.reload()
    by = {Path(row["folder"]).name: row for row in project.runs.rows}
    assert by["long"]["duration"] == "2:03:09"
    assert by["open"]["duration"] == ""


def test_the_parameters_of_the_name_come_first_else_the_first_two(rig) -> None:
    project = rig()
    project.run("named", started=stamp(1), in_name=("stop",))
    project.run("none", started=stamp(2), in_name=())
    project.run("unlisted", started=stamp(3), in_name=("zzz",))
    project.reload()
    by = {Path(row["folder"]).name: row["parameters"] for row in project.runs.rows}
    assert by["named"] == "stop = 2 V"
    assert by["none"] == "vds = 0.1 V, start = 0 V"
    assert by["unlisted"] == "vds = 0.1 V, start = 0 V"


def test_every_outcome(rig) -> None:
    project = rig()
    for index, (name, state) in enumerate(
        [
            ("done", "done"),
            ("stopped", "stopped"),
            ("failed", "failed"),
            ("interrupted", "interrupted"),
            ("left", "running"),
            ("odd", "something-else"),
        ]
    ):
        project.run(name, started=stamp(index), state=state)
    project.reload()
    by = {Path(row["folder"]).name: row["outcome"] for row in project.runs.rows}
    # a run left `running` by an app that ended is interrupted; only a run that is going is running
    assert by == {
        "done": "done",
        "stopped": "stopped",
        "failed": "failed",
        "interrupted": "interrupted",
        "left": "interrupted",
        "odd": "failed",
    }
    project.active.add(project.project / "left")
    project.reload()
    by = {Path(row["folder"]).name: row["outcome"] for row in project.runs.rows}
    assert by["left"] == "running"


def test_the_tags_in_their_order(rig) -> None:
    project = rig()
    project.run("none", started=stamp(0))
    project.run("unsafe", started=stamp(1), safe=False, not_safe=("m: stuck",))
    project.run("sim", started=stamp(2), simulated=True)
    project.run("nolim", started=stamp(3), no_limits=("m",))
    project.run("all", started=stamp(4), safe=False, simulated=True, no_limits=("m",))
    project.reload()
    by = {Path(row["folder"]).name: row["tags"] for row in project.runs.rows}
    assert by == {
        "none": [],
        "unsafe": ["not-safe"],
        "sim": ["simulated"],
        "nolim": ["no-limits"],
        "all": ["not-safe", "simulated", "no-limits"],
    }


def test_an_old_record_with_nothing_but_a_start_still_lists(rig) -> None:
    project = rig()
    (project.project / "old").mkdir()
    Store(project.project / "old" / "run.json", None).write(
        {
            "format": RECORD_FORMAT,
            "source": {"instruments": {}},
            "started": stamp(2),
            "state": "done",
        }
    )
    project.reload()
    (row,) = project.runs.rows
    assert row["outcome"] == "done" and row["tags"] == [] and row["parameters"] == ""
    assert row["duration"] == "" and row["points"] == 0


def filtered(project, text: str) -> list[str]:
    project.runs.filter = text
    return sorted(paths(project.runs.rows))


def test_the_filter_matches_each_word_in_any_text_ignoring_case(rig) -> None:
    project = rig()
    project.run(
        "a", name="S12", sample="Graphene", experiment="Transfer curve", notes="warm"
    )
    project.run(
        "b",
        name="S13",
        sample="graphite",
        experiment="Output curve",
        notes="Cold start",
    )
    project.run("c", name="S14", sample="Silicon", experiment="Transfer curve")
    project.reload()
    assert filtered(project, "") == ["a", "b", "c"]
    assert filtered(project, "GRAPH") == ["a", "b"]
    assert filtered(project, "graph transfer") == [
        "a"
    ]  # every word, in any of the texts
    assert filtered(project, "transfer graph") == ["a"]
    assert filtered(project, "cold") == [
        "b"
    ]  # notes, all of them, not only the first line
    assert filtered(project, "s14") == ["c"]
    assert filtered(project, "  curve  ") == ["a", "b", "c"]
    assert filtered(project, "nothing like it") == []
    assert project.runs.total == 3  # the project still has three
    assert filtered(project, "") == ["a", "b", "c"]


def test_the_filter_reads_the_time_and_tells_its_change(rig) -> None:
    project = rig()
    project.run("a", started=stamp(0, day=1))
    project.run("b", started=stamp(0, day=2))
    project.reload()
    changes = []
    project.runs.filterChanged.connect(lambda: changes.append(project.runs.filter))
    rows = []
    project.runs.rowsChanged.connect(lambda: rows.append(len(project.runs.rows)))
    assert filtered(project, "2026-05-02") == ["b"]
    assert changes == ["2026-05-02"] and rows == [1]


def test_a_filter_stays_over_a_reload_and_a_new_run(rig) -> None:
    project = rig()
    project.run("a", name="keep")
    project.reload()
    project.runs.filter = "keep"
    project.run("b", name="keep too", started=stamp(7))
    project.run("c", name="other", started=stamp(8))
    project.reload()
    assert paths(project.runs.rows) == ["b", "a"] and project.runs.total == 3


def test_the_list_is_read_when_a_project_is_opened_and_while_loading_says_so(
    rig, held
) -> None:
    project = rig(enter=False)
    bridges = project.bridges
    quick_run(project.project / "a")
    gate = held("_read_list")
    loading = []
    project.runs.loadingChanged.connect(lambda: loading.append(project.runs.loading))
    assert bridges.shell.chooseProject("g")
    assert project.runs.loading and project.runs.rows == []
    until(gate.started.is_set, what="the job")
    gate.let_go()
    project.settle()
    assert loading == [True, False]
    assert paths(project.runs.rows) == ["a"]


def test_the_list_is_read_off_the_window_thread(rig, monkeypatch) -> None:
    import threading

    project = rig(enter=False)
    seen = []
    real = runs_module._read_list
    monkeypatch.setattr(
        runs_module,
        "_read_list",
        lambda *a: (seen.append(threading.get_ident()), real(*a))[1],
    )
    assert project.bridges.shell.chooseProject("g")
    project.settle()
    assert seen and seen[0] != threading.get_ident()


def test_a_result_for_a_project_no_longer_open_is_dropped(rig, held) -> None:
    project = rig()
    bridges = project.bridges
    project.settle()
    other = bridges.context.data_folder.project_folder(
        bridges.shell.current_user(), "h"
    )
    quick_run(other / "x")
    quick_run(project.project / "a")
    gate = held("_read_list")
    project.runs.reload()
    until(gate.started.is_set, what="the slow job")
    assert bridges.shell.chooseProject("h")  # leaves g while its list is being read
    gate.let_go()
    project.settle()
    assert paths(project.runs.rows) == ["x"]  # h's, whenever g's job ended
    assert not project.runs.loading


def test_leaving_the_project_clears_the_list_and_drops_a_job_in_flight(
    rig, held
) -> None:
    project = rig()
    project.run("a")
    project.reload()
    gate = held("_read_list")
    project.runs.reload()
    until(gate.started.is_set, what="the job")
    project.bridges.shell.leaveProject()
    assert (
        project.runs.rows == [] and project.runs.total == 0 and not project.runs.loading
    )
    gate.let_go()
    until(lambda: not project.runs.launching(), what="the job's end to be delivered")
    assert project.runs.rows == []


def test_a_slower_older_read_never_replaces_a_newer_one(rig, held) -> None:
    project = rig()
    project.settle()
    project.run("a")
    gate = held("_read_list")
    project.runs.reload()  # held
    until(gate.started.is_set, what="the first job")
    project.run("b", started=stamp(5))
    gate.let_go()
    project.runs.reload()
    until(lambda: not project.runs.launching(), what="both jobs")
    assert not project.runs.loading
    assert paths(project.runs.rows) == ["b", "a"]


def test_the_parameters_of_a_row_carry_the_declared_labels_when_the_experiment_is_found(
    rig,
) -> None:
    project = rig()
    offers = Offers()
    project.runs.declared_from(offers)
    project.run(
        "a", parameters=(("vds", 0.1, "V"), ("n", 3, None)), in_name=("vds", "n")
    )
    project.reload()
    # the experiment is not found yet: the names
    (row,) = project.runs.rows
    assert row["parameters"] == "vds = 0.1 V, n = 3"
    assert all("label" not in value for value in row["values"])
    # found: its declared labels (a parameter it does not declare keeps its name)
    offers.offers = [
        {
            "name": "Transfer curve",
            "parameters": [{"name": "vds", "label": "Drain voltage Vds"}],
        }
    ]
    offers.offersChanged.emit()
    (row,) = project.runs.rows
    assert row["parameters"] == "Drain voltage Vds = 0.1 V, n = 3"
    assert [value.get("label") for value in row["values"]] == [
        "Drain voltage Vds",
        None,
    ]
    # another experiment of the same name in the list does not label this one
    offers.offers = [
        {"name": "Output curve", "parameters": [{"name": "vds", "label": "Other"}]}
    ]
    offers.offersChanged.emit()
    assert project.runs.rows[0]["parameters"] == "vds = 0.1 V, n = 3"
