"""The Analyses bridge on the real core and stored runs (M8 step 7a): what fits, the form, a real
run through a worker process (no bench), and the links between a record and the runs it read."""

from __future__ import annotations

import shutil
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from nanoapp_core import analyses as core_analyses
from nanoapp_core import samples, table
from nanoapp_core.bench import Bench as CoreBench
from nanoapp_core.record import Inputs, read_record
from nanoapp_core.runner import Runner, RunSettings

from nanoapp.bridges import analyses as analyses_module
from nanoapp.bridges.analyses import Analyses
from core_support import analyses as support
from tests.bridges_support import until
from tests.runs_support import Rig

pytest_plugins = ("tests.bridges_support", "tests.runs_support")

FET = {"vg": "V", "ids": "A", "elapsed": "s"}
MEAN = "means:means:mean"
EXPERIMENT = ("ana", "a:exp")


@dataclass
class Lab:
    rig: Rig
    bridge: Analyses
    folders: list[Path]
    finished: list[tuple[str, str, dict]]
    refused: list[tuple[str, str, dict]]

    @property
    def user(self) -> Path:
        return self.rig.bridges.shell.current_user().folder

    def run(self, folder: str, **fields: Any) -> str:
        fields.setdefault("user", self.user.name)
        fields.setdefault("project_name", self.rig.project.name)
        rows = fields.pop("rows", support.sweep())
        units = fields.pop("units", FET)
        return str(support.make_run(self.rig.project, folder, rows, units, **fields))

    def plugin(self, tmp_path: Path, blocks: list[dict]) -> None:
        support.plugin_of(tmp_path, "ana", blocks)
        self.folders[:] = [tmp_path / "plugins"]

    def wait_finished(self, count: int = 1) -> tuple[str, str, dict]:
        until(
            lambda: len(self.finished) >= count, what="the analysis to end", timeout=60
        )
        return self.finished[count - 1]


@pytest.fixture
def lab(rig: Callable[..., Rig], monkeypatch: pytest.MonkeyPatch) -> Any:
    built = rig()
    folders = [support.TEST_PLUGINS]
    monkeypatch.setattr(analyses_module, "_folders", lambda context: list(folders))
    monkeypatch.setattr(
        analyses_module,
        "_runner",
        lambda found: Runner(
            found,
            CoreBench({}, {}),
            settings=RunSettings(env=support.ENV, stop_grace=2.0),
        ),
    )
    bridge = Analyses(built.bridges.context, built.bridges.shell)
    finished: list[tuple[str, str, dict]] = []
    refused: list[tuple[str, str, dict]] = []
    bridge.finished.connect(lambda *a: finished.append(a))
    bridge.refusedProblem.connect(
        lambda action, problem: refused.append(
            (action, problem["code"], problem["facts"])
        )
    )
    yield Lab(built, bridge, folders, finished, refused)
    bridge.shutdown()
    bridge.release()


def names(items: list[dict]) -> list[str]:
    return [item["name"] for item in items]


def blocks() -> list[dict]:
    return [
        support.experiment_block("a:exp", "Transfer", analyses=("beta", "alpha")),
        support.analysis_block("a:alpha", "Alpha", {"vg": "V", "ids": "A"}),
        support.analysis_block("a:beta", "Beta", {"vg": "V"}),
        support.analysis_block(
            "a:gamma", {"en": "Gamma", "it": "Gamma it"}, {"vg": "V"}
        ),
        support.analysis_block("a:pair", "Pair", {"vg": "V"}, min=2),
        support.analysis_block("a:power", "Power", {"p": "W"}),
    ]


# --- what fits ----------------------------------------------------------------------------------


def test_offer_lists_suggested_first_then_by_name_then_what_does_not_fit(
    lab: Lab, tmp_path: Path
) -> None:
    lab.plugin(tmp_path, blocks())
    one = lab.run("r1", experiment=EXPERIMENT)
    items = lab.bridge.offer([one])
    assert names(items) == ["Beta", "Alpha", "Gamma", "Pair", "Power"]
    assert [i["fits"] for i in items] == [True, True, True, False, False]
    assert [i["suggested"] for i in items] == [True, True, False, False, False]
    first = items[0]
    assert first["ref"] == "ana:a:beta" and first["plugin"] == "ana"
    assert first["columns"] == [
        {
            "name": "vg",
            "unit": "V",
            "optional": False,
            "candidates": ["vg"],
            "pick": "vg",
        }
    ]
    assert (items[3]["problem"]["code"], items[3]["problem"]["facts"]) == (
        "few-runs",
        {"count": 2},
    )
    assert (items[4]["problem"]["code"], items[4]["problem"]["facts"]) == (
        "column",
        {"column": "p", "unit": "W"},
    )
    two = lab.bridge.offer([one, lab.run("r2", experiment=EXPERIMENT)])
    assert [i["name"] for i in two if i["fits"]][-1] == "Pair"


def test_offer_names_follow_the_language(lab: Lab, tmp_path: Path) -> None:
    lab.plugin(tmp_path, blocks())
    one = lab.run("r1", experiment=EXPERIMENT)
    lab.rig.bridges.context.language = "it"
    assert "Gamma it" in names(lab.bridge.offer([one]))


def test_a_suggestion_by_id_is_offered_first_and_named_in_each_language(
    lab: Lab, tmp_path: Path
) -> None:
    lab.plugin(
        tmp_path,
        [
            support.experiment_block("a:exp", "Transfer", analyses=("gamma",)),
            support.analysis_block("a:alpha", "Alpha", {"vg": "V"}),
            support.analysis_block(
                "a:gamma", {"en": "Gamma", "it": "Gamma it"}, {"vg": "V"}
            ),
        ],
    )
    one = lab.run("r1", experiment=EXPERIMENT)
    english = lab.bridge.offer([one])
    assert (names(english), [i["suggested"] for i in english]) == (
        ["Gamma", "Alpha"],
        [True, False],
    )
    lab.rig.bridges.context.language = "it"
    italian = lab.bridge.offer([one])
    assert (names(italian), [i["suggested"] for i in italian]) == (
        ["Gamma it", "Alpha"],
        [True, False],
    )


def test_offer_of_nothing_or_of_a_folder_that_is_no_run(lab: Lab) -> None:
    assert lab.bridge.offer([]) == []
    assert lab.bridge.offer([str(lab.user / "nowhere")]) == []
    assert lab.refused[-1][:2] == ("offer", "not-found")


# --- the form -----------------------------------------------------------------------------------


def test_the_form_holds_columns_settings_and_the_remembered_sample_fields(
    lab: Lab,
) -> None:
    one = lab.run("r1", sample="S1", units={"vg": "V", "Ids": "mA", "elapsed": "s"})
    samples.remember(lab.user, "S1", {"length": 2e-6})
    form = lab.bridge.formFor(MEAN, [one])
    assert form["name"] == "Mean current" and form["count"] == 1
    columns = {c["name"]: c for c in form["columns"]}
    assert columns["ids"]["candidates"] == ["Ids"] and columns["ids"]["pick"] == "Ids"
    assert columns["vds"]["optional"] and columns["vds"]["candidates"] == ["vg"]
    fields = {p["name"]: p for p in form["parameters"]}
    assert fields["length"]["sample"] and not fields["scale"]["sample"]
    assert fields["length"]["unit"] == "m" and fields["scale"]["kind"] == "number"
    assert form["values"] == {"scale": "1", "length": "2e-06"}
    assert form["samples"] == ["S1"]


def test_for_runs_of_several_samples_a_sample_field_has_one_value_per_sample(
    lab: Lab,
) -> None:
    a, b = lab.run("r1", sample="A"), lab.run("r2", sample="B")
    samples.remember(lab.user, "B", {"length": 4e-6})
    form = lab.bridge.formFor(MEAN, [a, b])
    assert form["samples"] == ["A", "B"]
    assert form["values"]["length"] == {"A": "", "B": "4e-06"}
    assert form["values"]["scale"] == "1"


def test_the_form_is_refused_when_the_analysis_does_not_fit(lab: Lab) -> None:
    one = lab.run("r1", units={"x": "A"})
    assert lab.bridge.formFor(MEAN, [one]) == {}
    code, facts = lab.refused[-1][1:]
    assert code == "column" and "vg" in str(facts)
    assert lab.bridge.formFor("nothing:here:at_all", [one]) == {}
    assert lab.refused[-1][1] == "no-plugin"


@pytest.mark.parametrize(
    ("damage", "code"),
    [("{ not json", "unreadable"), ('{"format": 99}', "record-format")],
)
def test_a_run_that_cannot_be_read_is_refused_with_its_cause(
    lab: Lab, damage: str, code: str
) -> None:
    one = lab.run("r1")
    (Path(one) / "run.json").write_text(damage, encoding="utf-8")
    assert lab.bridge.offer([one]) == []
    assert lab.refused[-1][:2] == ("offer", code)


def test_a_run_deleted_while_the_job_starts_is_refused_by_its_name(
    lab: Lab, monkeypatch: pytest.MonkeyPatch
) -> None:
    one = lab.run("r1")
    real = analyses_module._work

    def vanish(runner: Any, ref: str, folders: list[Path], *rest: Any) -> Any:
        shutil.rmtree(folders[0])
        return real(runner, ref, folders, *rest)

    monkeypatch.setattr(analyses_module, "_work", vanish)
    lab.bridge.start(MEAN, [one], {"scale": "1"}, MAPPING)
    until(lambda: lab.refused, what="the refusal")
    assert lab.refused[-1] == ("start", "not-found", {"name": "r1"})
    assert not lab.bridge.running and not lab.finished


def test_check_says_what_stops_start(lab: Lab, tmp_path: Path) -> None:
    needed = {"name": "width", "type": "float", "unit": "m"}
    lab.plugin(
        tmp_path,
        [
            support.analysis_block(
                "a:wide",
                "Wide",
                {"vg": "V", "ids": ("A")},
                optional=("ids",),
                parameters=[needed],
            )
        ],
    )
    one = lab.run("r1")
    ref = "ana:a:wide"
    form = lab.bridge.formFor(ref, [one])
    assert form["values"]["width"] == ""
    mapping = {"vg": "vg", "ids": "ids"}
    result = lab.bridge.check(ref, [one], form["values"], mapping)
    assert not result["ok"] and result["problems"]["width"]["code"] == "empty"
    ok = lab.bridge.check(ref, [one], {"width": "2e-6"}, mapping)
    assert ok == {"ok": True, "problems": {}}
    wrong = lab.bridge.check(ref, [one], {"width": "abc"}, mapping)
    assert wrong["problems"]["width"]["code"] == "not-a-number"
    missing = lab.bridge.check(ref, [one], {"width": "1"}, {"vg": "", "ids": ""})
    assert list(missing["problems"]) == [
        "column@vg"
    ]  # an optional column may stay empty
    other = lab.bridge.check(ref, [one], {"width": "1"}, {"vg": "elapsed"})
    assert other["problems"]["column@vg"]["code"] == "not-a-column"


def test_check_of_several_samples_names_the_sample_that_is_wrong(lab: Lab) -> None:
    a, b = lab.run("r1", sample="A"), lab.run("r2", sample="B")
    mapping = {"vg": "vg", "ids": "ids"}
    values = {"scale": "1", "length": {"A": "1e-6", "B": "x"}}
    result = lab.bridge.check(MEAN, [a, b], values, mapping)
    assert list(result["problems"]) == ["length@B"]
    assert lab.bridge.check(
        MEAN, [a, b], {"scale": "1", "length": {"A": "", "B": ""}}, mapping
    )["ok"]


# --- running ------------------------------------------------------------------------------------


MAPPING = {"vg": "vg", "ids": "ids"}


def test_start_runs_the_analysis_and_the_result_is_a_record_in_the_project(
    lab: Lab,
) -> None:
    one, two = lab.run("r1", sample="S1"), lab.run("r2", sample="S1")
    lab.bridge.start(MEAN, [one, two], {"scale": "2", "length": "3e-6"}, MAPPING)
    assert lab.bridge.running
    folder, state, error = lab.wait_finished()
    assert (state, error) == ("done", {})
    assert Path(folder).parent == lab.rig.project and Path(folder).is_dir()
    assert not lab.bridge.running
    record = read_record(Path(folder))
    assert record.made_by["kind"] == "analysis"
    assert isinstance(record.source, Inputs) and len(record.source.items) == 2
    # the sample field and the column choice are remembered
    assert samples.remembered(lab.user, "S1") == {"length": 3e-6}
    form = lab.bridge.formFor(MEAN, [one])
    assert form["values"]["length"] == "3e-06"


def test_runs_of_several_samples_remember_each_samples_own_value(lab: Lab) -> None:
    a, b = lab.run("r1", sample="A"), lab.run("r2", sample="B")
    values = {"scale": "1", "length": {"A": "1e-6", "B": "2e-6"}}
    lab.bridge.start(MEAN, [a, b], values, MAPPING)
    assert lab.wait_finished()[1] == "done"
    assert samples.remembered(lab.user, "A") == {"length": 1e-6}
    assert samples.remembered(lab.user, "B") == {"length": 2e-6}


def test_a_field_left_empty_is_forgotten_and_not_filled_back(lab: Lab) -> None:
    one = lab.run("r1", sample="S1")
    samples.remember(lab.user, "S1", {"length": 5e-6})
    lab.bridge.start(MEAN, [one], {"scale": "1", "length": ""}, MAPPING)
    assert lab.wait_finished()[1] == "done"
    assert samples.remembered(lab.user, "S1") == {}


def test_start_with_a_wrong_field_or_the_wrong_runs_is_refused(lab: Lab) -> None:
    one = lab.run("r1")
    lab.bridge.start(MEAN, [one], {"scale": "-1"}, MAPPING)
    assert lab.refused[-1] == ("start", "form-wrong", {})
    assert list(
        lab.bridge.check(MEAN, [one], {"scale": "-1"}, MAPPING)["problems"]
    ) == ["scale"]
    lab.bridge.start(MEAN, [one], {"scale": "1"}, {"vg": "vg"})
    assert lab.refused[-1] == ("start", "form-wrong", {})
    lab.bridge.start(MEAN, [lab.run("r2", units={"x": "A"})], {}, MAPPING)
    assert lab.refused[-1][:2] == ("start", "column")
    assert not lab.bridge.running and not lab.finished


LENGTHS = "means:means:lengths"


def test_two_samples_with_other_lengths_reach_the_analysis_as_two_calls(
    lab: Lab,
) -> None:
    runs = [
        lab.run("r1", name="One", sample="A"),
        lab.run("r2", name="Two", sample="B"),
        lab.run("r3", name="Three", sample="A"),
    ]
    values = {"length": {"A": "5e-5", "B": "1e-4"}}
    assert lab.bridge.check(LENGTHS, runs, values, MAPPING)["ok"]
    lab.bridge.start(LENGTHS, runs, values, MAPPING)
    folder, state, error = lab.wait_finished()
    assert state == "done", error
    rows = table.open_run(Path(folder)).table().to_pylist()
    assert {r["run"]: r["length"] for r in rows} == {
        "One": 5e-5,
        "Three": 5e-5,
        "Two": 1e-4,
    }
    assert samples.remembered(lab.user, "A") == {"length": 5e-5}
    assert samples.remembered(lab.user, "B") == {"length": 1e-4}


def test_a_needed_field_empty_for_one_sample_disables_start_and_names_it(
    lab: Lab, tmp_path: Path
) -> None:
    needed = {"name": "width", "type": "float", "unit": "m", "remember": "sample"}
    lab.plugin(
        tmp_path,
        [support.analysis_block("a:wide", "Wide", {"vg": "V"}, parameters=[needed])],
    )
    ref = "ana:a:wide"
    runs = [lab.run("r1", sample="A"), lab.run("r2", sample="B")]
    mapping = {"vg": "vg"}
    both = lab.bridge.check(ref, runs, {"width": {"A": "1e-6", "B": "2e-6"}}, mapping)
    assert both == {"ok": True, "problems": {}}
    one = lab.bridge.check(ref, runs, {"width": {"A": "1e-6", "B": ""}}, mapping)
    assert not one["ok"] and list(one["problems"]) == ["width@B"]
    other = lab.bridge.check(ref, runs, {"width": {"B": "2e-6"}}, mapping)
    assert list(other["problems"]) == ["width@A"]  # a sample with no text is empty too
    lab.bridge.start(ref, runs, {"width": {"A": "", "B": "2e-6"}}, mapping)
    assert lab.refused[-1] == ("start", "form-wrong", {})
    assert not lab.bridge.running


def test_a_stop_asked_while_the_runs_are_read_is_not_lost(
    lab: Lab, monkeypatch: pytest.MonkeyPatch
) -> None:
    one = lab.run("r1")
    real = core_analyses.run_analysis
    reading = threading.Event()
    go = threading.Event()

    def slow(*args: Any, **kwargs: Any) -> str:
        reading.set()
        assert go.wait(30)
        return real(*args, **kwargs)

    monkeypatch.setattr(core_analyses, "run_analysis", slow)
    lab.bridge.start("means:means:slow", [one], {}, {"vg": "vg"})
    assert reading.wait(30)
    lab.bridge.stop()  # the runner has no run yet: the first stop finds nothing
    go.set()
    folder, state, _ = lab.wait_finished()
    assert state == "stopped" and read_record(Path(folder)).raw["state"] == "stopped"


def _first_point(lab: Lab) -> bool:
    runner = lab.bridge._runner_now
    folder = runner.run_folder() if runner is not None else None
    journal = folder / "points.jsonl" if folder is not None else None
    return journal is not None and journal.exists() and journal.stat().st_size > 0


def test_a_stop_once_the_record_exists_but_before_the_run_goes_ends_it_as_stopped(
    lab: Lab, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The window: the run folder is made, the analysis is not going yet. The Stop is kept and
    # the run ends unstarted; it is said as an ending (with its folder), not as a refusal.
    one = lab.run("r1")
    real = Runner._open_record
    made, go = threading.Event(), threading.Event()

    def open_record(self: Runner, *args: Any, **kwargs: Any) -> None:
        real(self, *args, **kwargs)
        made.set()
        assert go.wait(30)

    monkeypatch.setattr(Runner, "_open_record", open_record)
    lab.bridge.start("means:means:slow", [one], {}, {"vg": "vg"})
    assert made.wait(30)
    lab.bridge.stop()
    go.set()
    until(lambda: lab.finished or lab.refused, 30, "the end")
    assert not lab.refused, lab.refused
    folder, state, error = lab.finished[0]
    assert state == "stopped" and error == {}
    assert read_record(Path(folder)).raw["state"] == "stopped"
    until(lambda: not lab.bridge.running, what="the end")
    lab.bridge.start(MEAN, [one], {}, MAPPING)  # the bridge is free again
    assert lab.wait_finished(2)[1] == "done"


def test_one_analysis_runs_at_a_time_and_stop_ends_it_as_stopped(lab: Lab) -> None:
    one = lab.run("r1")
    lab.bridge.start("means:means:slow", [one], {}, {"vg": "vg"})
    assert lab.bridge.running
    lab.bridge.start(MEAN, [one], {}, MAPPING)
    assert lab.refused[-1] == ("start", "analysis-running", {})
    # stopped before it is running, the job would end unstarted: wait for its first point
    until(lambda: _first_point(lab), what="the analysis going")
    lab.bridge.stop()
    folder, state, _ = lab.wait_finished()
    assert state == "stopped" and read_record(Path(folder)).raw["state"] == "stopped"


def test_a_crashing_analysis_ends_failed_with_a_record_and_a_reason(lab: Lab) -> None:
    one = lab.run("r1")
    lab.bridge.start("means:means:breaks", [one], {}, {"vg": "vg"})
    folder, state, error = lab.wait_finished()
    assert state == "failed" and error and Path(folder).is_dir()
    lab.bridge.start("means:means:crashes", [one], {}, {"vg": "vg"})
    _, state, error = lab.wait_finished(2)
    assert state == "failed" and error


# --- links --------------------------------------------------------------------------------------


def test_the_links_follow_a_rename_and_say_trashed_or_not_found(
    lab: Lab, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    one, two = lab.run("r1", sample="S"), lab.run("r2", sample="S")
    lab.bridge.start(MEAN, [one, two], {}, MAPPING)
    result, _, _ = lab.wait_finished()
    found = lab.bridge.analysesOf(one)
    assert [row["folder"] for row in found] == [result]
    assert found[0]["analysis"] == "Mean current" and found[0]["outcome"] == "done"
    assert [row["folder"] for row in lab.bridge.analysesOf(two)] == [result]
    assert lab.bridge.analysesOf(result) == []
    inputs = lab.bridge.inputsOf(result)
    assert [(i["state"], Path(i["folder"]).name) for i in inputs] == [
        ("found", "r1"),
        ("found", "r2"),
    ]
    assert inputs[0]["columns"] == {"vg": "vg", "ids": "ids"}
    # a rename is followed by the run's id
    Path(one).rename(Path(one).with_name("renamed"))
    assert lab.bridge.inputsOf(result)[0]["folder"].endswith("renamed")
    assert [
        r["folder"] for r in lab.bridge.analysesOf(str(Path(one).with_name("renamed")))
    ] == [result]
    # the trash, then nowhere
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    monkeypatch.setattr(core_analyses, "system_trash", lambda: [bin_])
    Path(two).rename(bin_ / "r2")
    states = [i["state"] for i in lab.bridge.inputsOf(result)]
    assert states == ["found", "trashed"]
    (bin_ / "r2").rename(tmp_path / "gone")
    states = [i["state"] for i in lab.bridge.inputsOf(result)]
    assert states == ["found", "not found"]
    assert lab.bridge.inputsOf(str(Path(one).with_name("renamed"))) == []


def test_a_plain_run_has_no_inputs_and_a_missing_folder_is_refused(lab: Lab) -> None:
    assert lab.bridge.inputsOf(lab.run("r1")) == []
    assert lab.bridge.inputsOf(str(lab.user / "none")) == []
    assert lab.refused[-1][0] == "inputsOf"


# --- registration ---------------------------------------------------------------------------------


def test_the_bridge_is_registered_for_qml_and_the_compare_bridge_with_it(
    qapp: Any, qml_engine: Any, load_qml: Any, context: Any, tmp_path: Path
) -> None:
    from nanoapp.bridges import register

    made = register(context, tmp_path / "i18n", qml_engine)
    assert isinstance(made.analyses, Analyses)
    root = load_qml(
        """
        import QtQml
        import NanoApp.Bridge
        QtObject { property bool idle: !Analyses.running }
        """
    )
    assert root.property("idle") is True
    made.close()


def test_the_compare_bridge_is_registered_under_its_name_once_it_exists(
    qapp: Any, qml_engine: Any, load_qml: Any, context: Any, tmp_path: Path
) -> None:
    pytest.importorskip("nanoapp.bridges.compare")
    from nanoapp.bridges import register

    made = register(context, tmp_path / "i18n", qml_engine)
    assert made.compare is not None
    root = load_qml(
        """
        import QtQml
        import NanoApp.Bridge
        QtObject { property int shared: Compare.shared }
        """
    )
    assert root.property("shared") == 0
    made.close()
