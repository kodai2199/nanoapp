"""The Run bridge's file parameter (M6.4 F7, Q5): read when picked, refused when the suffix or the
size is wrong, `files` tells what was read and whether it changed on disk since, and nothing
else changes until `readFileAgain`. Files under tmp_path only; fake control."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

from nanoapp_core.runcontrol import Request
from PySide6.QtCore import QUrl
from tests.bridges_support import until
from tests.run_support import collect_refusals, RunSet, open_project
from tools.fakes.run import FORM_PARAMETERS, make_offer

pytest_plugins = ("tests.bridges_support", "tests.run_support")

REF = "plug:mod:exp"
TABLE = {
    "name": "table",
    "type": "file",
    "suffixes": [".csv"],
    "max_kb": 1,
    "label": {"en": "Gate table", "it": "Tabella gate"},
}


def opened(rs: RunSet) -> Any:
    """The experiment with a file parameter `table` open; its control."""
    offer = make_offer(parameters=(*FORM_PARAMETERS, TABLE))
    rs.controls.setup = lambda control: setattr(control, "offer_list", [offer])
    control = open_project(rs)
    rs.experiments.open(REF)
    until(lambda: rs.run.experiment.get("parameters"), what="the form")
    # the last run's parameters are read in a job that fills the form when it lands: let it land
    until(lambda: not rs.run.launching(), what="the last read")
    return control


def write(path: Path, text: str) -> Path:
    path.write_bytes(text.encode("utf-8"))  # no CRLF from the platform
    return path


def chosen(rs: RunSet, path: Path | str) -> dict[str, Any]:
    rs.run.chooseFile("table", str(path))
    until(
        lambda: rs.run.files.get("table") or rs.run.problems.get("table"),
        what="the file",
    )
    return rs.run.files.get("table", {})


def last_value(control: Any) -> Any:
    """The file value the control's last form check was asked about."""
    until(lambda: control.called("form"), what="a check")
    return control.called("form")[-1][0].values["table"]


def picked_value(control: Any) -> Any:
    """The file value of the last form check that was asked about a file, or None."""
    values = [call[0].values["table"] for call in control.called("form")]
    return next((v for v in reversed(values) if v is not None), None)


def test_the_parameter_says_it_is_a_file(run_set: RunSet) -> None:
    opened(run_set)
    spec = next(p for p in run_set.run.experiment["parameters"] if p["name"] == "table")
    assert (spec["kind"], spec["suffixes"], spec["maxKb"]) == ("file", [".csv"], 1)
    assert run_set.run.files == {}
    assert run_set.run.values["table"] is None


def test_a_picked_file_is_read_and_checked(run_set: RunSet, tmp_path: Path) -> None:
    control = opened(run_set)
    path = write(tmp_path / "rows.csv", "1\n2\n3\n")
    before = len(control.called("form"))
    entry = chosen(run_set, path)
    data = b"1\n2\n3\n"
    assert entry == {
        "name": "rows.csv",
        "path": str(path),
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "changed": False,
    }
    assert run_set.run.values["table"] == entry  # QML never sees the bytes
    assert run_set.run.problems.get("table") is None
    until(lambda: len(control.called("form")) > before, what="the re-check")
    # an older check may land late: take the one asked about the picked file
    until(lambda: picked_value(control) is not None, what="the check of the file")
    value = picked_value(control)
    assert value["data"] == data and value["name"] == "rows.csv"
    assert value["sha256"] == entry["sha256"] and value["path"] == str(path)


def test_a_file_url_from_the_dialog_is_taken(run_set: RunSet, tmp_path: Path) -> None:
    opened(run_set)
    path = write(tmp_path / "rows.csv", "1\n")
    entry = chosen(run_set, QUrl.fromLocalFile(str(path)).toString())
    assert entry["path"] == str(path) and entry["name"] == "rows.csv"


def test_a_start_carries_the_bytes_and_the_hash(
    run_set: RunSet, tmp_path: Path
) -> None:
    control = opened(run_set)
    path = write(tmp_path / "rows.csv", "5;6\n")
    chosen(run_set, path)
    until(lambda: run_set.run.canStart, what="the form to be startable")
    run_set.run.start()
    until(lambda: control.called("start"), what="the start")
    value = control.called("start")[0][0].values["table"]
    assert value["data"] == b"5;6\n"
    assert value["sha256"] == hashlib.sha256(b"5;6\n").hexdigest()


def test_a_suffix_not_accepted_is_refused_with_the_accepted_ones(
    run_set: RunSet, tmp_path: Path
) -> None:
    opened(run_set)
    chosen(run_set, write(tmp_path / "rows.txt", "1\n"))
    assert run_set.run.files == {}
    problem = run_set.run.problems["table"]
    assert (problem["code"], problem["facts"]) == (
        "wrong-suffix",
        {"suffixes": [".csv"]},
    )
    assert problem["words"]["en"] == "must be a .csv file"
    assert run_set.run.values["table"] is None


def test_a_file_over_the_limit_is_refused_with_the_limit(
    run_set: RunSet, tmp_path: Path
) -> None:
    opened(run_set)
    chosen(run_set, write(tmp_path / "big.csv", "x" * 2048))
    assert run_set.run.files == {}
    problem = run_set.run.problems["table"]
    assert (problem["code"], problem["facts"]) == ("too-large", {"max_kb": 1})
    assert problem["words"]["en"] == "larger than 1 kB"


def test_a_file_that_cannot_be_read_is_refused_and_a_good_one_clears_it(
    run_set: RunSet, tmp_path: Path
) -> None:
    opened(run_set)
    chosen(run_set, tmp_path / "missing.csv")
    problem = run_set.run.problems["table"]
    assert problem["code"] == "file-unreadable" and problem["facts"]["reason"]
    chosen(run_set, write(tmp_path / "rows.csv", "1\n"))
    until(lambda: not run_set.run.problems.get("table"), what="the problem to go")
    assert run_set.run.files["table"]["name"] == "rows.csv"


def test_a_failed_pick_drops_the_file_before_it(
    run_set: RunSet, tmp_path: Path
) -> None:
    opened(run_set)
    chosen(run_set, write(tmp_path / "rows.csv", "1\n"))
    run_set.run.chooseFile("table", str(write(tmp_path / "rows.txt", "1\n")))
    until(lambda: run_set.run.problems.get("table"), what="the refusal")
    assert run_set.run.files == {}


def test_a_change_on_disk_is_told_and_nothing_else_changes_until_read_again(
    run_set: RunSet, tmp_path: Path
) -> None:
    control = opened(run_set)
    path = write(tmp_path / "rows.csv", "1\n2\n")
    first = chosen(run_set, path)
    until(lambda: control.called("form"), what="a check")
    until(
        lambda: (
            not run_set.run.launching("check")
            and not run_set.run._check.check_timer.isActive()
        ),
        what="the checks to settle",
    )
    run_set.run._edit.files.watch()
    until(lambda: not run_set.run.launching("watch"), what="the watch")
    assert run_set.run.files["table"]["changed"] is False  # untouched
    write(path, "1\n2\n3\n4\n")
    os.utime(path, ns=(1, 1))  # a time of its own, whatever the file system's grain
    checks = len(control.called("form"))
    run_set.run._edit.files.watch()
    until(lambda: run_set.run.files["table"]["changed"], what="the change")
    entry = run_set.run.files["table"]
    assert {k: v for k, v in entry.items() if k != "changed"} == {
        k: v for k, v in first.items() if k != "changed"
    }
    assert run_set.run.values["table"] == entry
    assert len(control.called("form")) == checks  # no new check: nothing changed
    assert last_value(control)["data"] == b"1\n2\n"
    run_set.run.readFileAgain("table")
    until(lambda: not run_set.run.files["table"]["changed"], what="the new read")
    entry = run_set.run.files["table"]
    assert (
        entry["size"] == 8
        and entry["sha256"] == hashlib.sha256(b"1\n2\n3\n4\n").hexdigest()
    )
    until(lambda: len(control.called("form")) > checks, what="the re-check")
    assert last_value(control)["data"] == b"1\n2\n3\n4\n"


def test_a_file_gone_from_the_disk_reads_as_changed(
    run_set: RunSet, tmp_path: Path
) -> None:
    opened(run_set)
    path = write(tmp_path / "rows.csv", "1\n")
    chosen(run_set, path)
    path.unlink()
    run_set.run._edit.files.watch()
    until(lambda: run_set.run.files["table"]["changed"], what="the change")


def test_read_again_of_an_unknown_or_empty_field_is_refused(run_set: RunSet) -> None:
    opened(run_set)
    seen = collect_refusals(run_set.run.refusedProblem)
    run_set.run.readFileAgain("table")  # nothing chosen yet
    run_set.run.readFileAgain("nope")
    run_set.run.chooseFile("vds", "x.csv")  # not a file field
    run_set.run.chooseFile("nope", "x.csv")
    assert [item[:2] for item in seen] == [
        ("readFileAgain", "impossible-state"),
        ("readFileAgain", "not-found"),
        ("chooseFile", "impossible-state"),
        ("chooseFile", "not-found"),
    ]


def test_a_form_taken_back_keeps_its_file(run_set: RunSet, tmp_path: Path) -> None:
    control = opened(run_set)
    chosen(run_set, write(tmp_path / "rows.csv", "1\n2\n"))
    # the check of the opened form came first, with no file: wait for the one of the file
    until(lambda: picked_value(control) is not None, what="the check of the file")
    value = picked_value(control)
    run_set.run.setValue("n", "7")
    run_set.run.defaults()  # clears everything, the file too
    assert run_set.run.files == {} and run_set.run.values["table"] is None
    request = Request(REF, {"n": 4, "table": value})
    assert run_set.run.fill_form(request) is None
    entry = run_set.run.files["table"]
    assert entry["name"] == "rows.csv" and entry["size"] == 4
    assert run_set.run.values["table"] == entry
    again = run_set.run.present_request()
    assert again is not None and again.values["table"] == value


def test_set_value_clears_a_file_and_refuses_text_for_it(
    run_set: RunSet, tmp_path: Path
) -> None:
    opened(run_set)
    chosen(run_set, write(tmp_path / "rows.csv", "1\n"))
    seen = collect_refusals(run_set.run.refusedProblem)
    run_set.run.setValue("table", "something")
    assert [item[:2] for item in seen] == [("setValue", "impossible-state")]
    assert "table" in run_set.run.files
    run_set.run.setValue("table", None)
    assert run_set.run.files == {} and run_set.run.values["table"] is None


def test_run_again_keeps_the_file_the_form_has(run_set: RunSet, tmp_path: Path) -> None:
    # a past run's parameters carry a file without its bytes: the chosen file stays
    opened(run_set)
    entry = chosen(run_set, write(tmp_path / "rows.csv", "1\n2\n"))
    old = {"table": {"name": "old.csv", "sha256": "0" * 64, "path": "inputs/old.csv"}}
    run_set.run.useParameters(REF, {**old, "vds": 0.2}, "S2")
    until(lambda: run_set.run.values.get("vds") == "0.2", what="the values")
    assert run_set.run.files.get("table") == entry
    assert run_set.run.values["table"] == entry
