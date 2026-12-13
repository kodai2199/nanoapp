"""The Runs bridge's opened run: its facts, plots and log, notes, exports, the file manager, the trash (M6 step 7a)."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest
from nanoapp_core.record import RECORD_FORMAT
from nanoapp_core.store import read_json
from PySide6.QtCore import QCoreApplication, QEvent

from tests.bridges_support import until
from tests.runs_support import make_record_run, paths, quick_run, signals, stamp

pytest_plugins = ("tests.bridges_support", "tests.runs_support")


def opened_rig(rig, name: str = "r", **fields):
    """A project with one real run listed and opened."""
    project = rig()
    folder = project.real(name, **fields)
    project.reload()
    assert project.open(folder) == []
    return project, folder


# opening


def test_an_opened_run_tells_what_the_record_and_the_table_hold(rig) -> None:
    project, folder = opened_rig(
        rig,
        notes="warm sample",
        points=5,
        log=(("info", "core", "started"), ("warning", "core", "slow")),
    )
    opened = project.runs.opened
    assert opened == {
        "folder": str(folder),
        "folderName": "r",
        "project": "g",
        "here": True,
        "title": "Transfer curve",
        "ref": "scenarios:scenarios:scenarios:tagged",
        "name": "S12",
        "sample": "chip 4",
        "notes": "warm sample",
        "when": stamp(0),
        "outcome": "done",
        "tags": [],
        "points": 5,
        "duration": "01:04",
        "safe": True,
        "notSafe": [],
        "notSafeWhy": [],
        "reason": {},
        "error": "",
        "errorDetail": "",
        "parameters": [
            {
                "name": "vds",
                "label": "vds",
                "value": 0.1,
                "unit": "V",
                "text": "0.1 V",
                "shown": "0.1",
                "shownUnit": "V",
            },
            {
                "name": "start",
                "label": "start",
                "value": 0.0,
                "unit": "V",
                "text": "0 V",
                "shown": "0",
                "shownUnit": "V",
            },
            {
                "name": "stop",
                "label": "stop",
                "value": 2.0,
                "unit": "V",
                "text": "2 V",
                "shown": "2",
                "shownUnit": "V",
            },
        ],
        "roles": [
            {
                "role": "gate",
                "instrument": "m",
                "channel": "a",
                "limits": "max_voltage 10, max_step 0.5",
                "limitItems": [
                    {"name": "max_voltage", "text": "10", "unit": "V"},
                    {"name": "max_step", "text": "0.5", "unit": "V"},
                ],
                "simulated": False,
                "noLimits": False,
            },
            {
                "role": "drain",
                "instrument": "m",
                "channel": "",
                "limits": "",
                "limitItems": [],
                "simulated": False,
                "noLimits": False,
            },
        ],
        "exports": [],
        "interrupted": False,
        # what the source card and "Analyses of this run" read (M8)
        "kind": "experiment",
        "inputs": [],
        "analyses": [],
    }
    assert [line["text"] for line in project.runs.log] == ["started", "slow"]
    assert (
        project.runs.log[1]["level"] == "warning"
        and project.runs.log[1]["source"] == "core"
    )
    assert project.runs.log[0]["time"]


def test_open_says_done_and_changes_the_three_properties(rig) -> None:
    project = rig()
    folder = project.real("r")
    project.reload()
    seen = []
    for name in ("openedChanged", "plotsChanged", "logChanged"):
        getattr(project.runs, name).connect(lambda name=name: seen.append(name))
    refused, done = signals(project.runs)
    project.runs.open(str(folder))
    until(lambda: done, what="the run to open")
    assert done == [("open", str(folder))] and refused == []
    assert seen == ["openedChanged", "plotsChanged", "logChanged"]


def test_the_plots_are_filled_with_the_saved_points(rig) -> None:
    project, _ = opened_rig(
        rig, points=7, plots=(("vg", "i"), {"x": "vg", "y": "i", "log_y": True})
    )
    first, second = project.runs.plots
    assert first["title"] == "i / vg" and first["logY"] is False
    assert second["logY"] is True
    assert first["feed"].count == 7 and second["feed"].count == 7
    assert first["feed"].xName == "vg" and first["feed"].yUnit == "A"
    assert first["feed"].xUnit == "V" and first["feed"].yName == "i"


def test_a_run_with_no_plot_has_none_and_a_plot_of_a_missing_column_is_empty(
    rig,
) -> None:
    project, _ = opened_rig(rig, plots=())
    assert project.runs.plots == []
    project.runs.close()
    folder = project.real("two", plots=(("vg", "nothing"), "junk"))
    project.reload()
    assert project.open(folder) == []
    (only,) = project.runs.plots
    assert only["feed"].count == 0


def test_the_log_of_ten_thousand_lines_comes_in_one_piece(rig) -> None:
    project = rig()
    folder = project.real(
        "long", log=tuple(("info", "experiment", f"line {n}") for n in range(10_000))
    )
    project.reload()
    changes = []
    project.runs.logChanged.connect(lambda: changes.append(len(project.runs.log)))
    assert project.open(folder) == []
    assert changes == [10_000]


def test_an_error_has_a_sentence_and_details_with_the_last_log_lines(rig) -> None:
    project, _ = opened_rig(
        rig,
        state="failed",
        safe=False,
        not_safe=("m: could not be made safe",),
        error="The experiment raised ZeroDivisionError\nin sweep.py, line 9",
        log=tuple(
            ("error" if n == 7 else "info", "experiment", f"step {n}") for n in range(8)
        ),
    )
    opened = project.runs.opened
    assert opened["outcome"] == "failed" and opened["safe"] is False
    assert opened["error"] == "The experiment raised ZeroDivisionError"
    assert opened["notSafe"] == ["m: could not be made safe"] and opened["tags"] == [
        "not-safe"
    ]
    assert "in sweep.py, line 9" in opened["errorDetail"]
    assert "step 7" in opened["errorDetail"] and "step 2" not in opened["errorDetail"]


def test_a_not_safe_text_has_the_code_and_facts_its_log_line_kept(rig) -> None:
    said = {"detail": "stuck", "role": "gate", "where": "m:a"}
    project, _ = opened_rig(
        rig,
        state="failed",
        safe=False,
        not_safe=("gate (m:a): stuck", "m: plain"),
        log=(
            (
                "info",
                "core",
                "m: could not be brought to its safe state: gate (m:a): stuck",
                "not-safe",
                {
                    "name": "m",
                    "problem": "gate (m:a): stuck",
                    "problemCode": "driver-said",
                    "problemFacts": said,
                },
            ),
        ),
    )
    (driver, plain) = project.runs.opened["notSafeWhy"]
    assert (driver["code"], driver["facts"]) == ("driver-said", said)
    assert driver["words"]["en"] == "gate (m:a): The plugin says: “stuck”"
    assert plain == {}


def test_simulated_and_no_limits_show_in_the_tags_and_the_roles(rig) -> None:
    project, _ = opened_rig(rig, simulated=True, no_limits=("m:a",))
    opened = project.runs.opened
    assert opened["tags"] == ["simulated", "no-limits"]
    gate, drain = opened["roles"]
    assert gate["simulated"] is True and gate["noLimits"] is True
    assert drain["simulated"] is True and drain["noLimits"] is False


def test_close_leaves_the_run(rig) -> None:
    project, _ = opened_rig(rig)
    feed = project.runs.plots[0]["feed"]
    project.runs.close()
    assert (
        project.runs.opened == {}
        and project.runs.plots == []
        and project.runs.log == []
    )
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    import shiboken6

    assert not shiboken6.isValid(feed)


def test_leaving_the_project_closes_the_opened_run(rig) -> None:
    project, _ = opened_rig(rig)
    project.bridges.shell.leaveProject()
    assert project.runs.opened == {} and project.runs.plots == []


def test_a_run_outside_the_open_project_is_refused(rig, tmp_path: Path) -> None:
    project = rig()
    below = quick_run(project.project / "sub" / "deep")
    elsewhere = quick_run(tmp_path / "elsewhere")
    refused, _ = signals(project.runs)
    for text in (str(below), str(elsewhere), "", str(project.project / "none"), "a\0b"):
        project.runs.open(text)
    assert [item[:2] for item in refused] == [("open", "not-found")] * 5
    assert project.runs.opened == {}


# a record or a table that cannot be read


def test_a_damaged_table_is_refused_with_a_sentence_and_the_run_stays_listed(
    rig,
) -> None:
    project = rig()
    folder = project.real("bad")
    (folder / "points.parquet").write_bytes(b"this is not parquet")
    project.reload()
    refused, done = signals(project.runs)
    project.runs.open(str(folder))
    until(lambda: refused, what="the refusal")
    action, code, sentence = refused[0]
    assert (
        (action, code) == ("open", "unreadable") and sentence and "\n" not in sentence
    )
    assert done == [] and project.runs.opened == {}
    assert paths(project.runs.rows) == ["bad"]


def test_a_record_of_another_format_is_refused_as_such(rig) -> None:
    project = rig()
    folder = quick_run(project.project / "new")
    data = read_json(folder / "run.json")
    data["format"] = 99
    (folder / "run.json").write_text(json.dumps(data), encoding="utf-8")
    project.reload()
    refused, _ = signals(project.runs)
    project.runs.open(str(folder))
    until(lambda: refused, what="the refusal")
    assert (
        refused[0][:2] == ("open", "other-format")
        and "another development version" in refused[0][2]
    )


def test_a_damaged_log_line_in_the_middle_is_refused_and_a_torn_last_one_is_not(
    rig,
) -> None:
    project = rig()
    folder = project.real("log", log=(("info", "core", "a"), ("info", "core", "b")))
    with (folder / "log.jsonl").open("a", encoding="utf-8") as out:
        out.write('{"time": "x", "level": "info", "sour')  # torn: the app died writing
    project.reload()
    assert project.open(folder) == []
    assert [line["text"] for line in project.runs.log] == ["a", "b"]
    lines = (folder / "log.jsonl").read_text(encoding="utf-8").splitlines()
    (folder / "log.jsonl").write_text(
        "\n".join([lines[0], "garbage", lines[1]]) + "\n", encoding="utf-8"
    )
    assert [item[:2] for item in project.open(folder)] == [("open", "unreadable")]


# an interrupted run


def test_an_interrupted_run_is_completed_when_opened_and_says_so(rig) -> None:
    project = rig()
    folder = project.real("cut", state="running", points=3, ended=None)
    project.reload()
    assert project.runs.rows[0]["outcome"] == "interrupted"
    assert read_json(folder / "run.json")["state"] == "running"
    assert project.open(folder) == []
    opened = project.runs.opened
    assert opened["interrupted"] is True and opened["outcome"] == "interrupted"
    assert opened["points"] == 3 and project.runs.plots[0]["feed"].count == 3
    assert read_json(folder / "run.json")["state"] == "interrupted"
    until(
        lambda: not project.runs.loading and project.runs.rows[0]["points"] == 3,
        what="its row",
    )
    assert project.runs.rows[0]["outcome"] == "interrupted"


def test_a_run_that_is_going_is_opened_as_it_is(rig) -> None:
    project = rig()
    folder = project.real("going", state="running", points=2, ended=None)
    project.active.add(folder)
    project.reload()
    assert project.runs.rows[0]["outcome"] == "running"
    assert project.open(folder) == []
    assert (
        project.runs.opened["outcome"] == "running"
        and project.runs.opened["interrupted"] is False
    )
    assert read_json(folder / "run.json")["state"] == "running"  # nothing was completed


# notes


def test_notes_are_written_to_the_record_and_read_back(rig) -> None:
    project, folder = opened_rig(rig, notes="first")
    refused, done = signals(project.runs)
    project.runs.setNotes("second line\nsmudge")
    until(lambda: refused or done, what="the notes")  # a job: the answer comes later
    assert refused == [] and done == [("setNotes", str(folder))]
    assert project.runs.opened["notes"] == "second line\nsmudge"
    assert read_json(folder / "run.json")["notes"] == "second line\nsmudge"
    assert project.runs.rows[0]["notes"] == "second line"
    project.runs.filter = "smudge"  # the filter reads the new notes
    assert paths(project.runs.rows) == ["r"]
    project.runs.close()
    assert project.open(folder) == []
    assert project.runs.opened["notes"] == "second line\nsmudge"


def test_notes_of_the_run_that_is_going_are_refused(rig) -> None:
    project = rig()
    folder = project.real("going", state="running", ended=None, notes="mine")
    project.active.add(folder)
    project.reload()
    assert project.open(folder) == []
    refused, done = signals(project.runs)
    project.runs.setNotes("changed")
    assert refused == [("setNotes", "in-run", str(folder))] and done == []
    assert read_json(folder / "run.json")["notes"] == "mine"


def test_notes_with_no_opened_run_are_refused(rig) -> None:
    project = rig()
    refused, _ = signals(project.runs)
    project.runs.setNotes("x")
    assert refused == [("setNotes", "not-found", "")]


# exports


def exported(project, kind: str) -> list[str]:
    refused, done = signals(project.runs)
    project.runs.export(kind)
    until(lambda: refused or done, what=f"the {kind} export")
    assert refused == [], refused
    return [item[1] for item in done]


@pytest.mark.parametrize("kind", ["csv", "feather", "png"])
def test_each_export_lands_in_the_runs_exports_folder_and_never_over_a_file(
    rig, kind: str
) -> None:
    project, folder = opened_rig(rig)
    (first,) = exported(project, kind)
    assert Path(first).parent == folder / "exports" and Path(first).is_file()
    assert Path(first).suffix == f".{kind}"
    assert project.runs.opened["exports"] == [
        {"kind": kind, "path": first, "name": Path(first).name}
    ]
    before = Path(first).read_bytes()
    (second,) = exported(project, kind)
    assert second != first and Path(second).is_file()
    assert Path(first).read_bytes() == before  # the first was left alone
    assert [item["path"] for item in project.runs.opened["exports"]] == sorted(
        [first, second]
    )


def test_an_export_of_a_csv_holds_the_points(rig) -> None:
    project, _ = opened_rig(rig, points=4)
    (path,) = exported(project, "csv")
    with open(path, encoding="utf-8-sig", newline="") as source:
        rows = list(csv.reader(source))
    assert rows[0][:2] == ["vg [V]", "i [A]"] and len(rows) == 5


def test_a_png_export_of_two_plots_says_the_folder(rig) -> None:
    project, folder = opened_rig(rig, plots=(("vg", "i"), ("elapsed", "i")))
    (shown,) = exported(project, "png")
    assert Path(shown) == folder / "exports"
    assert len(list((folder / "exports").glob("*.png"))) == 2


def test_an_export_that_cannot_be_made_is_refused(rig) -> None:
    project = rig()
    refused, done = signals(project.runs)
    project.runs.export("csv")  # nothing opened
    project.runs.export("pdf")
    assert [item[:2] for item in refused] == [
        ("export", "not-found"),
        ("export", "invalid"),
    ]
    assert done == []


def test_the_run_list_is_exported_into_the_project_with_a_free_name(rig) -> None:
    project = rig()
    for index in range(3):
        project.run(f"r{index}", started=stamp(index), name=f"S{index}")
    project.reload()
    refused, done = signals(project.runs)
    project.runs.exportList("csv")
    until(lambda: done, what="the list")
    first = Path(done[0][1])
    assert (
        done[0][0] == "exportList"
        and first.parent == project.project
        and first.is_file()
    )
    with open(first, encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    assert [row["name"] for row in rows] == [
        "S2",
        "S1",
        "S0",
    ]  # newest first, as listed
    assert rows[0]["folder"] == "r2"
    project.runs.filter = "S1"
    project.runs.exportList("csv")
    until(lambda: len(done) == 2, what="the second list")
    second = Path(done[1][1])
    assert second != first and second.parent == project.project
    with open(second, encoding="utf-8-sig", newline="") as source:
        assert [row["name"] for row in csv.DictReader(source)] == [
            "S1"
        ]  # what is shown
    project.runs.exportList("feather")
    until(lambda: len(done) == 3, what="the feather list")
    assert Path(done[2][1]).suffix == ".feather" and Path(done[2][1]).is_file()
    assert refused == []
    assert project.runs.total == 3  # the exported files are not runs


def test_a_list_export_with_a_wrong_kind_is_refused(rig) -> None:
    project = rig()
    refused, _ = signals(project.runs)
    project.runs.exportList("png")
    assert refused == [("exportList", "invalid", "png")]


# the file manager, the trash, the form


def test_show_opens_the_run_folder_and_an_empty_text_means_the_opened_run(
    rig, shown_folders
) -> None:
    project, folder = opened_rig(rig)
    refused, done = signals(project.runs)
    project.runs.show(str(folder))
    project.runs.show("")
    assert shown_folders == [folder, folder]
    assert done == [("show", str(folder))] * 2 and refused == []


def test_show_refuses_what_is_not_a_run_of_the_project(
    rig, shown_folders, tmp_path: Path
) -> None:
    project = rig()
    refused, done = signals(project.runs)
    project.runs.show("")  # nothing opened
    project.runs.show(str(tmp_path))
    assert [item[:2] for item in refused] == [("show", "not-found")] * 2
    assert shown_folders == [] and done == []


def test_trash_moves_the_folder_reloads_and_closes_it_if_opened(rig, trashed) -> None:
    project, folder = opened_rig(rig)
    other = project.run("other", started=stamp(5))
    project.reload()
    refused, done = signals(project.runs)
    project.runs.trash(str(folder))
    until(lambda: refused or done, what="the trash")  # a job: the answer comes later
    assert [path.name for path in trashed] == ["0-r"] and not folder.exists()
    assert project.runs.opened == {} and project.runs.plots == []
    until(lambda: not project.runs.loading and project.runs.total == 1, what="the list")
    assert paths(project.runs.rows) == ["other"] and other.exists()
    assert done == [("trash", str(folder))] and refused == []


def test_trash_of_another_run_keeps_the_opened_one(rig, trashed) -> None:
    project, folder = opened_rig(rig)
    other = project.run("other", started=stamp(5))
    project.reload()
    project.runs.trash(str(other))
    until(lambda: not project.runs.loading and project.runs.total == 1, what="the list")
    assert project.runs.opened["folder"] == str(folder)


def test_trash_of_the_run_that_is_going_is_refused(rig, trashed) -> None:
    project = rig()
    folder = project.real("going", state="running", ended=None)
    project.active.add(folder)
    project.reload()
    refused, done = signals(project.runs)
    project.runs.trash(str(folder))
    assert refused == [("trash", "in-run", str(folder))] and done == []
    assert trashed == [] and folder.exists()


def test_a_refusing_trash_says_why_and_changes_nothing(rig, refusing_trash) -> None:
    project, folder = opened_rig(rig)
    refused, done = signals(project.runs)
    project.runs.trash(str(folder))
    until(lambda: refused or done, what="the trash")
    assert refused == [("trash", "no-trash", "no trash here")] and done == []
    assert folder.exists() and project.runs.opened["folder"] == str(folder)
    project.runs.trash("")
    assert refused[-1][:2] == ("trash", "not-found")


def test_use_values_asks_for_the_form_with_the_values_and_the_sample(rig) -> None:
    project = rig()
    folder = project.real("r", sample="chip 9")
    project.reload()
    wanted = []
    project.runs.parametersWanted.connect(lambda *a: wanted.append(a))
    project.runs.useParameters(str(folder))
    until(lambda: wanted, what="the values")
    (ref, values, sample, picks) = wanted[0]
    assert len(wanted) == 1
    assert (ref, values, sample) == (
        "scenarios:scenarios:tagged",
        {"vds": 0.1, "start": 0.0, "stop": 2.0},
        "chip 9",
    )
    assert set(picks) == {"gate", "drain"}


def test_use_values_of_a_run_outside_the_project_is_refused(
    rig, tmp_path: Path
) -> None:
    project = rig()
    refused, _ = signals(project.runs)
    wanted = []
    project.runs.parametersWanted.connect(lambda *a: wanted.append(a))
    project.runs.useParameters(str(quick_run(tmp_path / "x")))
    assert refused[0][:2] == ("useParameters", "not-found") and wanted == []


def test_the_helpers_make_runs_with_the_cores_own_writer(rig) -> None:
    project = rig()
    folder = make_record_run(project.project / "w")
    assert sorted(entry.name for entry in folder.iterdir()) == [
        "log.jsonl",
        "points.parquet",
        "run.json",
    ]


def _record_of_roles(limit_units: dict | None) -> dict:
    row = {"name": "source", "instrument": "m", "channel": "a"}
    if limit_units is not None:
        row["limit_units"] = limit_units
    limits = {
        "source": {"max_level": 5.0, "max_voltage": 10.0, "max_frequency": 1000.0}
    }
    return {
        "format": RECORD_FORMAT,
        "source": {
            "bench": {
                "roles": [row],
                "instruments": [{"name": "m", "simulated": False, "limits": limits}],
            }
        },
    }


def test_a_limit_takes_its_unit_from_the_record() -> None:
    from nanoapp.bridges.runs.reading import _roles

    [role] = _roles(_record_of_roles({"max_level": "V", "max_frequency": "Hz"}), set())
    assert [(i["name"], i["unit"]) for i in role["limitItems"]] == [
        ("max_level", "V"),
        ("max_voltage", "V"),  # not in the record: the table of the first-party kinds
        ("max_frequency", "Hz"),
    ]


def test_an_old_record_without_limit_units_falls_back_to_the_table() -> None:
    from nanoapp.bridges.runs.reading import _roles

    [role] = _roles(_record_of_roles(None), set())
    assert [i["unit"] for i in role["limitItems"]] == ["", "V", ""]
