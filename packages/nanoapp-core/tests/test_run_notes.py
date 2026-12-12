"""The run list's newer facts, the values a form starts from, and notes written later."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest
from nanoapp_core.export import export_run_list
from nanoapp_core.record import LOG, RECORD_FORMAT, RUN_FILE
from nanoapp_core.store import Store, read_json
from nanoapp_core.datafolder import DataFolder, last_parameters, set_notes


def record(started="2026-11-28T13:02:13.512+00:00", experiment="Transfer curve", **kw):
    data = {
        "format": RECORD_FORMAT,
        "run": "r1",
        "name": "S12",
        "sample": "chip 4",
        "notes": "first",
        "user": {"name": "Giulio"},
        "project": "g",
        "made_by": {"kind": "experiment", "name": experiment},
        "parameters": [{"name": "vds", "value": 0.1, "unit": "V"}],
        "state": "done",
        "started": started,
        "ended": started,
        "points": 3,
    }
    bench = {
        key: kw.pop(key)
        for key in ("roles", "instruments", "safe", "not_safe", "no_limits")
        if key in kw
    }
    data["source"] = {"bench": bench}
    data.update(kw)
    return data


def put(folder: Path, data: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    Store(folder / RUN_FILE, None).write(data)
    return folder


def only(folder: Path):
    (summary,) = DataFolder(folder.parent).runs(folder)
    return summary


# what the summary reads


def test_an_old_record_gives_the_empty_answers(tmp_path) -> None:
    put(tmp_path / "g" / "r", record())
    summary = only(tmp_path / "g")
    assert summary.simulated is False
    assert summary.no_limits == ()
    assert summary.safe is None
    assert summary.not_safe == ()


def test_a_new_record_gives_all_four(tmp_path) -> None:
    put(
        tmp_path / "g" / "r",
        record(
            instruments=[
                {"name": "a", "simulated": False},
                {"name": "b", "simulated": True},
            ],
            no_limits={"accepted": "x", "instruments": ["gate", "drain"], "text": "t"},
            safe=False,
            not_safe=["smu1"],
        ),
    )
    summary = only(tmp_path / "g")
    assert summary.simulated is True
    assert summary.no_limits == ("gate", "drain")
    assert summary.safe is False
    assert summary.not_safe == ("smu1",)


@pytest.mark.parametrize(
    "extra",
    [
        {"instruments": "nope", "no_limits": 3, "safe": "yes", "not_safe": "smu1"},
        {"instruments": [None, 4], "no_limits": {"instruments": None}, "safe": 1},
        {"instruments": None, "no_limits": [], "safe": None, "not_safe": None},
    ],
)
def test_odd_values_are_read_as_the_empty_answers(tmp_path, extra) -> None:
    put(tmp_path / "g" / "r", record(**extra))
    summary = only(tmp_path / "g")
    assert (summary.simulated, summary.no_limits, summary.safe) == (False, (), None)
    assert summary.not_safe == ()


def test_safe_true_is_kept(tmp_path) -> None:
    put(tmp_path / "g" / "r", record(safe=True))
    assert only(tmp_path / "g").safe is True


def test_the_exported_list_has_a_simulated_column(tmp_path) -> None:
    put(tmp_path / "g" / "a", record(instruments=[{"simulated": True}]))
    put(tmp_path / "g" / "b", record(started="2026-11-28T14:00:00.000+00:00"))
    rows = [r.row(tmp_path) for r in DataFolder(tmp_path).runs(tmp_path / "g")]
    path = export_run_list(rows, tmp_path / "out" / "runs.csv", "csv")
    with open(path, encoding="utf-8-sig", newline="") as f:
        table = list(csv.DictReader(f))
    assert [r["simulated"] for r in table] == ["false", "true"]
    for column in ("no_limits", "safe", "not_safe"):
        assert column in table[0]


# the values a form starts from


def test_last_values_is_the_newest_run_of_that_experiment(tmp_path) -> None:
    project = tmp_path / "g"
    params = lambda v: [{"name": "vds", "value": v, "unit": "V"}]  # noqa: E731
    put(
        project / "old", record("2026-01-01T00:00:00.000+00:00", parameters=params(0.1))
    )
    put(
        project / "new",
        record("2026-03-01T00:00:00.000+00:00", parameters=params(0.5), sample="S9"),
    )
    put(
        project / "other",
        record("2026-05-01T00:00:00.000+00:00", experiment="Output curve"),
    )
    assert last_parameters(project, "Transfer curve") == {
        "parameters": {"vds": 0.5},
        "sample": "S9",
    }
    assert last_parameters(project, "Output curve")["parameters"] == {"vds": 0.1}


def test_last_values_is_none_without_a_run(tmp_path) -> None:
    project = tmp_path / "g"
    assert last_parameters(project, "Transfer curve") is None  # no folder at all
    project.mkdir()
    assert last_parameters(project, "Transfer curve") is None
    put(project / "r", record(experiment="Other"))
    assert last_parameters(project, "Transfer curve") is None


def test_last_values_does_not_look_in_subprojects_or_at_broken_records(
    tmp_path,
) -> None:
    project = tmp_path / "g"
    put(project / "sub" / "deeper" / "r", record("2027-01-01T00:00:00.000+00:00"))
    (project / "bad").mkdir(parents=True)
    (project / "bad" / RUN_FILE).write_text("{", encoding="utf-8")
    put(
        project / "nostart",
        {
            "format": RECORD_FORMAT,
            "made_by": {"kind": "experiment", "name": "Transfer curve"},
        },
    )
    put(
        project / "noexp",
        {"format": RECORD_FORMAT, "started": "2027-01-01T00:00:00.000+00:00"},
    )
    assert last_parameters(project, "Transfer curve") is None
    put(project / "good", record("2026-01-01T00:00:00.000+00:00", sample=None))
    assert last_parameters(project, "Transfer curve") == {
        "parameters": {"vds": 0.1},
        "sample": "",
    }


# notes


def test_set_notes_rewrites_the_record_whole(tmp_path) -> None:
    folder = put(tmp_path / "g" / "r", record(extra={"keep": [1, 2]}))
    before = read_json(folder / RUN_FILE)
    set_notes(folder, "Second try\nwith Ω and µ")
    after = read_json(folder / RUN_FILE)
    assert after["notes"] == "Second try\nwith Ω and µ"
    assert {k: v for k, v in after.items() if k != "notes"} == {
        k: v for k, v in before.items() if k != "notes"
    }
    assert only(tmp_path / "g").notes == "Second try\nwith Ω and µ"
    assert sorted(p.name for p in folder.iterdir()) == [RUN_FILE]  # no temp file left
    set_notes(folder, "")
    assert read_json(folder / RUN_FILE)["notes"] == ""


def test_set_notes_refuses_what_is_not_a_run(tmp_path) -> None:
    with pytest.raises(ValueError):
        set_notes(tmp_path / "nothing", "x")
    (tmp_path / "project").mkdir()
    with pytest.raises(ValueError):
        set_notes(tmp_path / "project", "x")
    assert list((tmp_path / "project").iterdir()) == []  # nothing was made
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / RUN_FILE).write_text("[1]", encoding="utf-8")
    with pytest.raises(ValueError):
        set_notes(broken, "x")
    (broken / RUN_FILE).write_text("{", encoding="utf-8")
    with pytest.raises(ValueError):
        set_notes(broken, "x")
    assert (broken / RUN_FILE).read_text(encoding="utf-8") == "{"


# a run going, an interrupted run, a write that fails


def running(**kw) -> dict:
    columns = [{"name": "vg", "unit": "V"}]
    return record(
        run="r-run", state="running", ended=None, points=0, columns=columns, **kw
    )


def test_set_notes_refuses_a_run_that_is_going(tmp_path) -> None:
    folder = put(tmp_path / "g" / "r", running())
    before = (folder / RUN_FILE).read_bytes()
    with pytest.raises(ValueError, match="writer"):
        set_notes(folder, "x", active=[folder])
    with pytest.raises(ValueError, match="writer"):
        set_notes(
            folder, "x", active={tmp_path / "g" / ".." / "g" / "r"}
        )  # same folder
    assert (folder / RUN_FILE).read_bytes() == before


def test_set_notes_of_a_finished_run_ignores_the_active_runs_of_others(
    tmp_path,
) -> None:
    folder = put(tmp_path / "g" / "r", record())
    other = put(tmp_path / "g" / "o", running())
    set_notes(folder, "fine", active=[other])
    assert read_json(folder / RUN_FILE)["notes"] == "fine"


def test_an_interrupted_run_is_completed_then_its_notes_are_written(tmp_path) -> None:
    folder = put(tmp_path / "g" / "r", running())
    set_notes(folder, "left over")
    data = read_json(folder / RUN_FILE)
    assert data["notes"] == "left over"
    assert data["state"] == "interrupted"  # completed the way open_run does it
    assert data["ended"] is not None and data["points"] == 0
    assert "interrupted" in (folder / LOG).read_text(encoding="utf-8").lower()
    assert sorted(p.name for p in folder.iterdir() if p.name.startswith(".")) == []


def test_an_interrupted_run_of_another_format_is_refused_untouched(tmp_path) -> None:
    folder = put(tmp_path / "g" / "r", running(format=999))
    before = (folder / RUN_FILE).read_bytes()
    with pytest.raises(ValueError, match="another development version"):
        set_notes(folder, "x")
    assert (folder / RUN_FILE).read_bytes() == before


def test_an_interrupted_record_that_cannot_be_completed_is_refused_untouched(
    tmp_path,
) -> None:
    data = running()
    del data["columns"]
    folder = put(tmp_path / "g" / "r", data)
    before = (folder / RUN_FILE).read_bytes()
    with pytest.raises(ValueError, match="cannot be completed"):
        set_notes(folder, "x")
    assert (folder / RUN_FILE).read_bytes() == before


def test_a_failed_write_keeps_the_old_record_and_leaves_no_temp(
    tmp_path, monkeypatch
) -> None:
    folder = put(tmp_path / "g" / "r", record())
    before = (folder / RUN_FILE).read_bytes()

    def broken(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr("nanoapp_core.record.os.replace", broken)
    with pytest.raises(OSError, match="disk full"):
        set_notes(folder, "new")
    assert (folder / RUN_FILE).read_bytes() == before
    assert [p.name for p in folder.iterdir()] == [RUN_FILE]


def test_last_values_looks_at_experiment_runs_only(tmp_path) -> None:
    project = tmp_path / "g"
    put(project / "exp", record("2026-01-01T00:00:00.000+00:00", sample="from run"))
    # an analysis result that is called like the experiment, and newer
    put(
        project / "ana",
        record(
            "2026-06-01T00:00:00.000+00:00",
            sample="from analysis",
            source={"inputs": []},
            made_by={"kind": "analysis", "name": "Transfer curve"},
        ),
    )
    assert last_parameters(project, "Transfer curve")["sample"] == "from run"
