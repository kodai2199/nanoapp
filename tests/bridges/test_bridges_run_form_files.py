"""Review fixes of the Run bridge's form (M6.4 step 6, batch A): files in flight, optional-role
picks, a manifest-only reload, picks off the bench, the core's own at_end, refused files,
fill_form's typing, choices as text, a waiting `useParameters` and a stale confirmation. Fake
control and bench roles; files under tmp_path only."""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path
from typing import Any

from tools.fakes import run as run_fake
from nanoapp_core.experiments import check_parameter_specs
from nanoapp_core.formcheck import Pick
from nanoapp_core.runcontrol import Request
from nanoapp_sdk.tooling.manifest import spec_from_data

from nanoapp.bridges.run import filereads as runmod
from tests.bridges_support import until
from tests.run_support import (
    LOCKIN_BENCH,
    RunSet,
    bench_role,
    collect_refusals,
    open_lockin,
    open_project,
    set_bench_roles,
)
from tools.fakes.run import make_offer
from tests.bridges.test_bridges_run_file import REF, opened, write
from tests.bridges.test_bridges_run_roles import change, offering, requests

pytest_plugins = ("tests.bridges_support", "tests.run_support")


def file_jobs(rs: RunSet) -> bool:
    return rs.run.launching(f"file:{REF}:table")


def slow_reads(monkeypatch: Any) -> threading.Event:
    """Every file read waits for the returned event."""
    gate = threading.Event()
    real = runmod._read_file

    def slow(path: str, spec: Any) -> Any:
        gate.wait(5)
        return real(path, spec)

    monkeypatch.setattr(runmod, "_read_file", slow)
    return gate


def landed(rs: RunSet, gate: threading.Event) -> None:
    """Let the reads in flight finish and the bridge take their answers in."""
    gate.set()
    until(lambda: not file_jobs(rs), what="the reads done")


# A1: a read still in flight lands on a form the person has since changed


def test_stale_read_after_clear(run_set: RunSet, tmp_path: Path, monkeypatch) -> None:
    opened(run_set)
    path = write(tmp_path / "rows.csv", "1\n")
    gate = slow_reads(monkeypatch)
    run_set.run.chooseFile("table", str(path))
    run_set.run.setValue("table", None)
    landed(run_set, gate)
    assert not run_set.run.files and run_set.run.values["table"] is None


def test_stale_read_after_defaults(
    run_set: RunSet, tmp_path: Path, monkeypatch
) -> None:
    opened(run_set)
    path = write(tmp_path / "rows.csv", "1\n")
    gate = slow_reads(monkeypatch)
    run_set.run.chooseFile("table", str(path))
    run_set.run.defaults()
    landed(run_set, gate)
    assert not run_set.run.files and run_set.run.values["table"] is None


def test_a_read_landing_after_the_start_is_not_taken_in(
    run_set: RunSet, tmp_path: Path, monkeypatch
) -> None:
    control = opened(run_set)
    until(lambda: run_set.run.canStart, what="Start on")
    path = write(tmp_path / "rows.csv", "1\n")
    gate = slow_reads(monkeypatch)
    control.start_gate = hold = threading.Event()
    try:
        run_set.run.chooseFile("table", str(path))
        run_set.run.start()
        assert run_set.run.locked is True
        landed(run_set, gate)
        assert not run_set.run.files and run_set.run.values["table"] is None
    finally:
        hold.set()


def test_a_read_landing_after_a_request_was_taken_back_is_not_taken_in(
    run_set: RunSet, tmp_path: Path, monkeypatch
) -> None:
    opened(run_set)
    path = write(tmp_path / "late.csv", "1\n")
    gate = slow_reads(monkeypatch)
    run_set.run.chooseFile("table", str(path))
    data = b"9\n"
    given = {
        "name": "given.csv",
        "data": data,
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    assert run_set.run.fill_form(Request(REF, {"table": given})) is None
    landed(run_set, gate)
    assert run_set.run.files["table"]["name"] == "given.csv"


# A2: an optional role takes one pick


def test_optional_second_pick(run_set: RunSet) -> None:
    open_lockin(run_set)
    run = run_set.run
    seen = collect_refusals(run.refusedProblem)
    run.addPick("meter", "dmm:v")  # refused: the bench's pick is there
    assert len(run.picks["meter"]) == 1
    run.setPickChannel("meter", 1, "dmm:v")
    assert len(run.picks["meter"]) == 1
    assert ("setPickChannel", "full") in [(a, c) for a, c, _ in seen]


# A3: a manifest-only change reaches the form


def test_a_manifest_only_reload_reaches_the_form(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    run = run_set.run
    assert run.experiment["confirms"] is True
    block = control.specs[run_fake.LOCKIN].to_data()
    del block["confirm"]
    block["roles"][1]["settings"][1]["default"] = 2.5
    control.specs[run_fake.LOCKIN] = spec_from_data(block)
    run_set.experiments.reload()
    until(lambda: run.experiment["confirms"] is False, what="the new manifest")
    sources = next(r for r in run.experiment["roles"] if r["name"] == "sources")
    assert sources["settings"][1]["default"] == "2.5"


# A4: a bench change never deletes a pick


def without(*names: str) -> tuple[dict[str, Any], ...]:
    """The lock-in bench with these roles' channels missing."""
    return tuple(
        r | {"missingCode": "not-on-this-pc"} if r["name"] in names else r
        for r in LOCKIN_BENCH
    )


def test_a_pick_off_the_bench_stays_blocks_start_and_comes_back(
    run_set: RunSet,
) -> None:
    control = open_lockin(run_set)
    run = run_set.run
    run.setPickSetting("sources", 0, "use", "inner")
    run.setPickAtEnd("sources", 0, "keep")
    until(lambda: run.canStart, what="Start on")
    mine = run.picks["sources"][0]
    set_bench_roles(run_set, without("sources[0]"))
    assert run.picks["sources"][0] == mine  # settings and at_end kept
    until(
        lambda: (
            run.problems.get("sources", {}).get("code") == "not-on-bench"
            and run.problems["sources"]["facts"] == {"channels": ["smu1:a"]}
        ),
        what="the problem",
    )
    until(lambda: not run.canStart, what="Start off")
    assert run.blocker["code"] == "field" and run.blocker["facts"]["field"] == "sources"
    assert [p.channel for p in requests(control)[-1].roles["sources"]] == ["sr830:aux1"]
    set_bench_roles(run_set, LOCKIN_BENCH)
    until(lambda: "sources" not in run.problems and run.canStart, what="cleared")
    assert run.picks["sources"][0] == mine
    assert [p.channel for p in requests(control)[-1].roles["sources"]] == [
        "smu1:a",
        "sr830:aux1",
    ]


# A5: the core's own at_end until the person picks one


def test_a_new_pick_leaves_the_at_end_to_the_core(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    run = run_set.run
    picks = run.picks
    assert [p["atEnd"] for p in picks["lockin"] + picks["sources"]] == [None] * 3
    assert picks["lockin"][0]["atEndDefault"] == "keep"
    assert [p["atEndDefault"] for p in picks["sources"]] == ["zero", "zero"]
    assert picks["meter"][0]["atEndDefault"] == "keep"
    roles = requests(control)[-1].roles
    assert roles["lockin"] == Pick("sr830:ref", {}, None)
    assert [p.at_end for p in roles["sources"]] == [None, None]
    request = change(run_set, control, lambda: run.setPickAtEnd("sources", 1, "keep"))
    assert run.picks["sources"][1]["atEnd"] == "keep"
    assert request.roles["sources"][1].at_end == "keep"
    assert request.roles["sources"][0].at_end is None
    run.addPick("meter", "dmm:v")  # refused, still none
    run.removePick("sources", 0)
    request = change(run_set, control, lambda: run.addPick("sources", "smu1:a"))
    assert request.roles["sources"][1].at_end is None


def test_a_kinds_first_at_end_is_the_default_when_the_role_declares_none(
    run_set: RunSet,
) -> None:
    roles = tuple(
        bench_role(f"sources[{i}]", f"smu1:{c}", at_ends=("keep", "zero"))
        for i, c in enumerate("ab")
    )
    control = open_lockin(run_set, LOCKIN_BENCH[:1] + roles + LOCKIN_BENCH[3:])
    pick = run_set.run.picks["sources"][0]
    assert pick["atEndDefault"] == "keep" and pick["atEnd"] is None
    offered = run_set.run.experiment["roles"]
    sources = next(r for r in offered if r["name"] == "sources")
    assert [e["atEnds"] for e in sources["offered"]] == [["keep", "zero"]] * 2
    assert sources["atEnds"] == ["keep", "zero"]
    assert requests(control)[-1].roles["sources"][0].at_end is None


def test_a_none_at_end_stays_none_when_a_request_is_put_back(run_set: RunSet) -> None:
    open_lockin(run_set)
    run = run_set.run
    asked = Request(
        run_fake.LOCKIN,
        {},
        roles={
            "lockin": Pick("sr830:ref", {}, None),
            "sources": (Pick("smu1:a", {}, None), Pick("sr830:aux1", {}, "keep")),
        },
    )
    assert run.fill_form(asked) is None
    assert [p["atEnd"] for p in run.picks["sources"]] == [None, "keep"]
    assert run.picks["lockin"][0]["atEnd"] is None
    run.useParametersWithRoles(
        run_fake.LOCKIN,
        {},
        "S",
        {"sources": [{"channel": "smu1:a", "settings": {}, "atEnd": None}]},
    )
    until(lambda: run.sample == "S", what="the values")
    assert run.picks["sources"][0]["atEnd"] is None


def test_a_format_one_experiment_sends_no_explicit_at_end(run_set: RunSet) -> None:
    run_set.run._bench_roles = lambda: [  # type: ignore[method-assign]
        bench_role("gate", "smu1:a"),
        bench_role("drain", "smu1:b"),
    ]
    control = open_project(run_set)
    run_set.experiments.open(REF)
    until(lambda: run_set.run.folderName, what="the form")
    roles = requests(control)[-1].roles
    assert roles == {
        "gate": Pick("smu1:a", {}, None),
        "drain": Pick("smu1:b", {}, None),
    }


# A6: a refused file blocks Start


def test_a_refused_file_blocks_start_and_a_failed_read_again_keeps_the_file(
    run_set: RunSet, tmp_path: Path
) -> None:
    opened(run_set)
    run = run_set.run
    until(lambda: run.canStart, what="Start on")
    wrong = write(tmp_path / "rows.txt", "1\n")
    run.chooseFile("table", str(wrong))
    until(lambda: run.problems.get("table"), what="the refusal")
    assert run.problems["table"]["code"] == "wrong-suffix"
    until(
        lambda: (
            run.blocker.get("code") == "field"
            and run.blocker["facts"]["field"] == "table"
        ),
        what="the blocker",
    )
    assert run._check.form_ok is False and not run.canStart
    path = write(tmp_path / "rows.csv", "1\n")
    run.chooseFile("table", str(path))
    until(lambda: run.files.get("table") and run.canStart, what="the file")
    held = run.values["table"]
    path.unlink()
    run.readFileAgain("table")
    until(lambda: run.problems.get("table"), what="the problem")
    assert run.problems["table"]["code"] == "file-unreadable"
    assert run.files["table"]["name"] == "rows.csv" and run.values["table"] == held
    until(lambda: not run.canStart, what="Start off")


# A7: a cancelled dialog and a URL that is not a local file


def test_a_cancelled_dialog_changes_nothing(run_set: RunSet, tmp_path: Path) -> None:
    opened(run_set)
    run = run_set.run
    run.chooseFile("table", str(write(tmp_path / "rows.csv", "1\n")))
    until(lambda: run.files.get("table"), what="the file")
    seen = collect_refusals(run.refusedProblem)
    before = dict(run.files)
    run.chooseFile("table", "")
    assert not file_jobs(run_set) and run.files == before and run.problems == {}
    assert seen == []


def test_a_url_that_is_not_a_local_file_is_refused_and_keeps_the_file(
    run_set: RunSet, tmp_path: Path
) -> None:
    opened(run_set)
    run = run_set.run
    run.chooseFile("table", str(write(tmp_path / "rows.csv", "1\n")))
    until(lambda: run.files.get("table"), what="the file")
    for text in ("ftp://host/rows.csv", "file:"):
        run.chooseFile("table", text)
        until(
            lambda: run.problems.get("table", {}).get("facts") == {"path": text},
            what="the refusal",
        )
        assert run.problems["table"]["code"] == "not-local"
        assert run.files["table"]["name"] == "rows.csv"
    until(lambda: not run.canStart, what="Start off")
    run.chooseFile("table", str(tmp_path / "rows.csv"))
    until(lambda: "table" not in run.problems and run.canStart, what="cleared")


# A8: fill_form types the values as the rest of the form does


def test_a_form_taken_back_holds_text_for_numbers(run_set: RunSet) -> None:
    open_project(run_set)
    run_set.experiments.open(REF)
    until(lambda: run_set.run.folderName, what="the form")
    asked = Request(
        REF,
        {"vds": 0.5, "n": 3, "mode": "b", "fast": True, "tag": "x"},
    )
    assert run_set.run.fill_form(asked) is None
    assert run_set.run.values["vds"] == "0.5"
    assert run_set.run.values["n"] == "3"
    assert run_set.run.values["fast"] is True
    assert (run_set.run.values["mode"], run_set.run.values["tag"]) == ("b", "x")


# A9: choices are text as a choice's value is


def test_numeric_choices_are_shown_as_text_and_the_core_takes_them(
    run_set: RunSet,
) -> None:
    gain = {"name": "gain", "type": "int", "choices": [1, 10, 100], "default": 10}
    ratio = {"name": "ratio", "type": "float", "choices": [0.5, 2.0], "default": 2.0}
    offer = make_offer(parameters=(gain, ratio))
    control = offering(run_set, offer)
    run_set.experiments.open(REF)
    until(lambda: run_set.run.experiment.get("parameters"), what="the form")
    run = run_set.run
    shown = {p["name"]: p for p in run.experiment["parameters"]}
    assert shown["gain"]["choices"] == ["1", "10", "100"]
    assert shown["ratio"]["choices"] == ["0.5", "2"]
    assert run.values["gain"] in shown["gain"]["choices"]
    assert run.values["ratio"] in shown["ratio"]["choices"]
    request = change(run_set, control, lambda: run.setValue("gain", "100"))
    converted, problems = check_parameter_specs([gain, ratio], request.values)
    assert problems == {} and converted == {"gain": 100, "ratio": 2.0}


# A10: a use-values that waits does not outlive the first load


def test_a_waiting_use_values_is_dropped_by_a_load_that_lacks_it(
    run_set: RunSet,
) -> None:
    run_set.controls.setup = lambda control: setattr(control, "offer_list", [])
    run = run_set.run
    control = open_project(run_set)
    assert run_set.experiments.offers == []
    run.useParametersWithRoles("plug:mod:exp", {}, "S9", None)
    assert run._edit.wanted is not None  # nothing offered, no read under way
    reads = len(control.called("offers"))
    run_set.experiments.reload()
    until(lambda: len(control.called("offers")) > reads, what="the read")
    until(lambda: not run_set.experiments.loading, what="the load done")
    until(lambda: run._edit.wanted is None, what="the wish dropped")
    control.offer_list = [make_offer()]
    run_set.experiments.reload()
    until(lambda: run_set.experiments.offers, what="the offers")
    assert run.sample != "S9" and run.experiment == {}


# A11: a confirmation the form outran says so


def test_a_confirmation_the_form_outran_is_refused_as_stale(run_set: RunSet) -> None:
    control = open_lockin(run_set)
    run = run_set.run
    until(lambda: run.canStart, what="Start on")
    control.confirm_gate = gate = threading.Event()
    seen = collect_refusals(run.refusedProblem)
    try:
        run.start()
        assert run.confirming is True
        run.setName("moved")
    finally:
        gate.set()
    until(lambda: not run.launching("confirm"), what="the answer")
    assert ("start", "stale", {}) in seen
    assert run.confirming is False and run.confirmation == []
    assert control.called("start") == []
