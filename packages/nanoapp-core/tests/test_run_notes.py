"""The run list's newer facts, the values a form starts from, and notes written later."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest
from nanoapp_core.export import export_run_list
from nanoapp_core.record import RUN_FILE, read_json, write_json
from nanoapp_core.workspace import Workspace, last_values, set_notes


def record(started="2026-11-28T13:02:13.512+00:00", experiment="Transfer curve", **kw):
    data = {
        "format": 1,
        "run": "r1",
        "name": "S12",
        "sample": "chip 4",
        "notes": "first",
        "user": {"name": "Giulio"},
        "group": "g",
        "experiment": {"name": experiment},
        "parameters": [{"name": "vds", "value": 0.1, "unit": "V"}],
        "state": "done",
        "started": started,
        "ended": started,
        "points": 3,
    }
    data.update(kw)
    return data


def put(folder: Path, data: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    write_json(folder / RUN_FILE, data)
    return folder


def only(folder: Path):
    (summary,) = Workspace(folder.parent).runs(folder)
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
    rows = [r.row(tmp_path) for r in Workspace(tmp_path).runs(tmp_path / "g")]
    path = export_run_list(rows, tmp_path / "out" / "runs.csv", "csv")
    with open(path, encoding="utf-8-sig", newline="") as f:
        table = list(csv.DictReader(f))
    assert [r["simulated"] for r in table] == ["false", "true"]
    for column in ("no_limits", "safe", "not_safe"):
        assert column in table[0]


# the values a form starts from


def test_last_values_is_the_newest_run_of_that_experiment(tmp_path) -> None:
    group = tmp_path / "g"
    params = lambda v: [{"name": "vds", "value": v, "unit": "V"}]  # noqa: E731
    put(group / "old", record("2026-01-01T00:00:00.000+00:00", parameters=params(0.1)))
    put(
        group / "new",
        record("2026-03-01T00:00:00.000+00:00", parameters=params(0.5), sample="S9"),
    )
    put(
        group / "other",
        record("2026-05-01T00:00:00.000+00:00", experiment="Output curve"),
    )
    assert last_values(group, "Transfer curve") == {
        "parameters": {"vds": 0.5},
        "sample": "S9",
    }
    assert last_values(group, "Output curve")["parameters"] == {"vds": 0.1}


def test_last_values_is_none_without_a_run(tmp_path) -> None:
    group = tmp_path / "g"
    assert last_values(group, "Transfer curve") is None  # no folder at all
    group.mkdir()
    assert last_values(group, "Transfer curve") is None
    put(group / "r", record(experiment="Other"))
    assert last_values(group, "Transfer curve") is None


def test_last_values_does_not_look_in_subgroups_or_at_broken_records(tmp_path) -> None:
    group = tmp_path / "g"
    put(group / "sub" / "deeper" / "r", record("2027-01-01T00:00:00.000+00:00"))
    (group / "bad").mkdir(parents=True)
    (group / "bad" / RUN_FILE).write_text("{", encoding="utf-8")
    put(group / "nostart", {"format": 1, "experiment": {"name": "Transfer curve"}})
    put(group / "noexp", {"format": 1, "started": "2027-01-01T00:00:00.000+00:00"})
    assert last_values(group, "Transfer curve") is None
    put(group / "good", record("2026-01-01T00:00:00.000+00:00", sample=None))
    assert last_values(group, "Transfer curve") == {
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
    (tmp_path / "group").mkdir()
    with pytest.raises(ValueError):
        set_notes(tmp_path / "group", "x")
    assert list((tmp_path / "group").iterdir()) == []  # nothing was made
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / RUN_FILE).write_text("[1]", encoding="utf-8")
    with pytest.raises(ValueError):
        set_notes(broken, "x")
    (broken / RUN_FILE).write_text("{", encoding="utf-8")
    with pytest.raises(ValueError):
        set_notes(broken, "x")
    assert (broken / RUN_FILE).read_text(encoding="utf-8") == "{"
