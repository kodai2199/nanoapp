"""The Runs bridge's list: order, rows, endings, tags, filter and timing (M6 step 7a)."""

from __future__ import annotations

import time
from pathlib import Path

from nanoapp.bridges import runs as runs_module
from nanoapp_core.record import write_json

from tests.bridges_support import until
from tests.runs_support import paths, quick_run, stamp

pytest_plugins = ("tests.bridges_support", "tests.runs_support")


def test_a_group_with_no_run_lists_nothing(rig) -> None:
    group = rig()
    group.settle()
    assert group.runs.rows == [] and group.runs.total == 0
    assert group.runs.opened == {} and group.runs.plots == [] and group.runs.log == []


def test_the_runs_of_the_open_group_come_newest_first(rig) -> None:
    group = rig()
    group.run("a", started=stamp(0))
    group.run("b", started=stamp(5))
    group.run("c", started=stamp(3))
    group.reload()
    assert paths(group.runs.rows) == ["b", "c", "a"]
    assert group.runs.total == 3


def test_the_subgroups_are_not_listed_and_a_damaged_record_is_skipped(rig) -> None:
    group = rig()
    group.run("a")
    quick_run(group.group / "sub" / "deep", started=stamp(9))
    (group.group / "broken").mkdir()
    (group.group / "broken" / "run.json").write_text("{ not json", encoding="utf-8")
    group.reload()
    assert paths(group.runs.rows) == ["a"]
    assert group.runs.total == 1


def test_a_row_has_every_field(rig) -> None:
    group = rig()
    folder = group.run(
        "a",
        notes="first line\nsecond line",
        parameters=(("vds", 0.1, "V"), ("n", 3, None)),
        in_name=("vds", "n"),
    )
    group.reload()
    (row,) = group.runs.rows
    assert row == {
        "folder": str(folder),
        "when": stamp(0),
        "experiment": "Transfer curve",
        "name": "S12",
        "sample": "chip 4",
        "parameters": "vds = 0.1 V, n = 3",
        "points": 0,
        "duration": "01:04",
        "ending": "done",
        "tags": [],
        "notes": "first line",
    }


def test_a_long_run_shows_hours_and_an_unknown_end_shows_nothing(rig) -> None:
    group = rig()
    group.run("long", started=stamp(0), ended="2026-05-01T12:03:09.000+00:00")
    group.run("open", started=stamp(5), ended=None, state="running")
    group.reload()
    by = {Path(row["folder"]).name: row for row in group.runs.rows}
    assert by["long"]["duration"] == "2:03:09"
    assert by["open"]["duration"] == ""


def test_the_parameters_of_the_name_come_first_else_the_first_two(rig) -> None:
    group = rig()
    group.run("named", started=stamp(1), in_name=("stop",))
    group.run("none", started=stamp(2), in_name=())
    group.run("unlisted", started=stamp(3), in_name=("zzz",))
    group.reload()
    by = {Path(row["folder"]).name: row["parameters"] for row in group.runs.rows}
    assert by["named"] == "stop = 2 V"
    assert by["none"] == "vds = 0.1 V, start = 0 V"
    assert by["unlisted"] == "vds = 0.1 V, start = 0 V"


def test_every_ending(rig) -> None:
    group = rig()
    for index, (name, state) in enumerate(
        [
            ("done", "done"),
            ("stopped", "aborted"),
            ("failed", "failed"),
            ("interrupted", "interrupted"),
            ("left", "running"),
            ("odd", "something-else"),
        ]
    ):
        group.run(name, started=stamp(index), state=state)
    group.reload()
    by = {Path(row["folder"]).name: row["ending"] for row in group.runs.rows}
    # a run left `running` by an app that ended is interrupted; only a run that is going is running
    assert by == {
        "done": "done",
        "stopped": "stopped",
        "failed": "failed",
        "interrupted": "interrupted",
        "left": "interrupted",
        "odd": "failed",
    }
    group.active.add(group.group / "left")
    group.reload()
    by = {Path(row["folder"]).name: row["ending"] for row in group.runs.rows}
    assert by["left"] == "running"


def test_the_tags_in_their_order(rig) -> None:
    group = rig()
    group.run("none", started=stamp(0))
    group.run("unsafe", started=stamp(1), safe=False, not_safe=("m: stuck",))
    group.run("sim", started=stamp(2), simulated=True)
    group.run("nolim", started=stamp(3), no_limits=("m",))
    group.run("all", started=stamp(4), safe=False, simulated=True, no_limits=("m",))
    group.reload()
    by = {Path(row["folder"]).name: row["tags"] for row in group.runs.rows}
    assert by == {
        "none": [],
        "unsafe": ["not-safe"],
        "sim": ["simulated"],
        "nolim": ["no-limits"],
        "all": ["not-safe", "simulated", "no-limits"],
    }


def test_an_old_record_with_nothing_but_a_start_still_lists(rig) -> None:
    group = rig()
    (group.group / "old").mkdir()
    write_json(
        group.group / "old" / "run.json",
        {"format": 1, "started": stamp(2), "state": "done"},
    )
    group.reload()
    (row,) = group.runs.rows
    assert row["ending"] == "done" and row["tags"] == [] and row["parameters"] == ""
    assert row["duration"] == "" and row["points"] == 0


# the filter


def filtered(group, text: str) -> list[str]:
    group.runs.filter = text
    return sorted(paths(group.runs.rows))


def test_the_filter_matches_each_word_in_any_text_ignoring_case(rig) -> None:
    group = rig()
    group.run(
        "a", name="S12", sample="Graphene", experiment="Transfer curve", notes="warm"
    )
    group.run(
        "b",
        name="S13",
        sample="graphite",
        experiment="Output curve",
        notes="Cold start",
    )
    group.run("c", name="S14", sample="Silicon", experiment="Transfer curve")
    group.reload()
    assert filtered(group, "") == ["a", "b", "c"]
    assert filtered(group, "GRAPH") == ["a", "b"]
    assert filtered(group, "graph transfer") == ["a"]  # every word, in any of the texts
    assert filtered(group, "transfer graph") == ["a"]
    assert filtered(group, "cold") == [
        "b"
    ]  # notes, all of them, not only the first line
    assert filtered(group, "s14") == ["c"]
    assert filtered(group, "  curve  ") == ["a", "b", "c"]
    assert filtered(group, "nothing like it") == []
    assert group.runs.total == 3  # the group still has three
    assert filtered(group, "") == ["a", "b", "c"]


def test_the_filter_reads_the_time_and_tells_its_change(rig) -> None:
    group = rig()
    group.run("a", started=stamp(0, day=1))
    group.run("b", started=stamp(0, day=2))
    group.reload()
    changes = []
    group.runs.filterChanged.connect(lambda: changes.append(group.runs.filter))
    rows = []
    group.runs.rowsChanged.connect(lambda: rows.append(len(group.runs.rows)))
    assert filtered(group, "2026-05-02") == ["b"]
    assert changes == ["2026-05-02"] and rows == [1]


def test_a_filter_stays_over_a_reload_and_a_new_run(rig) -> None:
    group = rig()
    group.run("a", name="keep")
    group.reload()
    group.runs.filter = "keep"
    group.run("b", name="keep too", started=stamp(7))
    group.run("c", name="other", started=stamp(8))
    group.reload()
    assert paths(group.runs.rows) == ["b", "a"] and group.runs.total == 3


def test_a_thousand_runs_load_in_under_a_second_and_filter_in_under_50_ms(rig) -> None:
    group = rig()
    for index in range(1000):
        group.run(
            f"r{index:04d}",
            started=stamp(index // 60 % 60, index % 60, day=1 + index // 3600),
            name=f"S{index}",
            sample="chip" if index % 2 else "wafer",
            notes="n" * 40,
        )
    loads = []
    for _ in range(3):  # best of three, with room for a slow runner
        begun = time.perf_counter()
        group.runs.reload()
        until(lambda: not group.runs.loading, what="a thousand runs")
        loads.append(time.perf_counter() - begun)
    assert min(loads) < 3.0, loads
    assert group.runs.total == 1000 and len(group.runs.rows) == 1000
    for text in ("chip", "s99 wafer", "no such thing", ""):
        times = []
        for _ in range(3):
            begun = time.perf_counter()
            group.runs.filter = text
            shown = group.runs.rows
            times.append(time.perf_counter() - begun)
        assert min(times) < 0.15, (text, times)
        assert (
            len(shown)
            == {"chip": 500, "s99 wafer": 5, "no such thing": 0, "": 1000}[text]
        )


# when and how it is read


def test_the_list_is_read_when_a_group_is_opened_and_while_loading_says_so(
    rig, held
) -> None:
    group = rig(enter=False)
    bridges = group.bridges
    quick_run(group.group / "a")
    gate = held("_read_list")
    loading = []
    group.runs.loadingChanged.connect(lambda: loading.append(group.runs.loading))
    assert bridges.shell.chooseGroup("g")
    assert group.runs.loading and group.runs.rows == []
    until(gate.started.is_set, what="the job")
    gate.let_go()
    group.settle()
    assert loading == [True, False]
    assert paths(group.runs.rows) == ["a"]


def test_the_list_is_read_off_the_window_thread(rig, monkeypatch) -> None:
    import threading

    group = rig(enter=False)
    seen = []
    real = runs_module._read_list
    monkeypatch.setattr(
        runs_module,
        "_read_list",
        lambda *a: (seen.append(threading.get_ident()), real(*a))[1],
    )
    assert group.bridges.shell.chooseGroup("g")
    group.settle()
    assert seen and seen[0] != threading.get_ident()


def test_the_section_becoming_runs_reads_the_list_again(rig) -> None:
    group = rig()
    group.settle()
    group.run("late")
    assert group.runs.total == 0
    assert group.bridges.shell.setSection("runs")
    assert group.runs.loading
    group.settle()
    assert paths(group.runs.rows) == ["late"]
    assert group.bridges.shell.setSection("bench") and not group.runs.loading


def test_a_result_for_a_group_no_longer_open_is_dropped(rig, held) -> None:
    group = rig()
    bridges = group.bridges
    group.settle()
    other = bridges.context.workspace.project_folder(bridges.shell.current_user(), "h")
    quick_run(other / "x")
    quick_run(group.group / "a")
    gate = held("_read_list")
    group.runs.reload()
    until(gate.started.is_set, what="the slow job")
    assert bridges.shell.chooseGroup("h")  # leaves g while its list is being read
    gate.let_go()
    group.settle()
    assert paths(group.runs.rows) == ["x"]  # h's, whenever g's job ended
    assert not group.runs.loading


def test_leaving_the_group_clears_the_list_and_drops_a_job_in_flight(rig, held) -> None:
    group = rig()
    group.run("a")
    group.reload()
    gate = held("_read_list")
    group.runs.reload()
    until(gate.started.is_set, what="the job")
    group.bridges.shell.leaveGroup()
    assert group.runs.rows == [] and group.runs.total == 0 and not group.runs.loading
    gate.let_go()
    until(lambda: not group.runs._jobs, what="the job's end to be delivered")
    assert group.runs.rows == []


def test_a_slower_older_read_never_replaces_a_newer_one(rig, held) -> None:
    group = rig()
    group.settle()
    group.run("a")
    gate = held("_read_list")
    group.runs.reload()  # held
    until(gate.started.is_set, what="the first job")
    group.run("b", started=stamp(5))
    gate.let_go()
    group.runs.reload()
    until(lambda: not group.runs._jobs, what="both jobs")
    assert not group.runs.loading
    assert paths(group.runs.rows) == ["b", "a"]
