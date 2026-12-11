"""Why an analysis cannot run: each reason carries a stable `code` and its `facts`, so the app
words it in its own language; the English sentence stays for the command line."""

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from nanoapp_core import analyses, table
from nanoapp_core.errors import Refused
from nanoapp_core.plugins import Coded

_spec = importlib.util.spec_from_file_location(
    "analyses_support", Path(__file__).with_name("analyses_support.py")
)
support = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(support)
block, plugin_of, make_run = support.analysis_block, support.plugin_of, support.make_run

FET = {"vg": "V", "ids": "A", "elapsed": "s"}


@pytest.fixture
def project(tmp_path):
    return tmp_path / "data" / "giulio" / "P"


def offer_of(tmp_path, columns, runs, **kwargs):
    plugin = plugin_of(tmp_path, "ana", [block("ana:a", "A", columns, **kwargs)])
    (offer,) = analyses.offers([plugin], runs)
    return offer, plugin


def coded(error):
    """`(code, facts)` of a `Refused`, or of the `Coded` a ValueError carries."""
    if isinstance(error, Refused):
        return error.code, dict(error.detail)
    first = error.args[0]
    assert isinstance(first, Coded)
    return first.code, dict(first.facts)


def going(run):
    data = json.loads((run / "run.json").read_text(encoding="utf-8"))
    data["state"] = "running"
    (run / "run.json").write_text(json.dumps(data), encoding="utf-8")


def test_a_run_still_recording_is_still_recording_with_its_name(tmp_path):
    plugin = plugin_of(tmp_path, "ana", [block("ana:a", "A", {"vg": "V"})])
    live = support.record_of({"vg": "V"}, state="running", name="Live sweep")
    with pytest.raises(Refused, match="still being recorded") as info:
        analyses.offer_for([plugin], "ana", [live])
    assert coded(info.value) == ("still-recording", {"run": "Live sweep"})


def test_a_run_going_when_the_inputs_are_read_says_the_same(tmp_path, project):
    run = make_run(project, "r1", support.sweep(3), FET)
    offer, _ = offer_of(tmp_path, {"vg": "V"}, [run])
    going(run)
    with pytest.raises(ValueError) as info:
        analyses.prepare(offer, [run])
    assert coded(info.value)[0] == "still-recording"


def test_a_folder_that_is_no_run_is_not_a_run(tmp_path):
    plugin = plugin_of(tmp_path, "ana", [block("ana:a", "A", {"vg": "V"})])
    nothing = tmp_path / "nothing"
    nothing.mkdir()
    runner = SimpleNamespace(plugins=[plugin])
    with pytest.raises(Refused, match="is not a run") as info:
        analyses.run_analysis(runner, "ana", [nothing], name=None)
    assert coded(info.value) == ("not-a-run", {"folder": str(nothing)})


def test_an_analysis_that_does_not_fit_says_what_lacks(tmp_path, project):
    one = make_run(project, "r1", [{"x": 1.0}], {"x": "ohm"}, run="a")
    wants = plugin_of(tmp_path, "ana", [block("ana:a", "A", {"vg": "V"})])
    with pytest.raises(Refused) as info:
        analyses.offer_for([wants], "ana", [one])
    code, facts = coded(info.value)
    assert (code, facts["column"], facts["unit"]) == ("column", "vg", "V")
    assert facts["ref"].endswith("ana:a")
    assert facts["name"] == "A"
    two = plugin_of(tmp_path, "two", [block("two:a", "T", {"x": "ohm"}, min=2, max=3)])
    with pytest.raises(Refused) as info:
        analyses.offer_for([two], "two", [one])
    assert coded(info.value)[0] == "few-runs"
    assert coded(info.value)[1]["count"] == 2


def test_an_analysis_whose_plugin_is_gone_keeps_the_plugins_code(tmp_path):
    with pytest.raises(Refused) as info:
        analyses.offer_for([], "ghost", [support.record_of({"vg": "V"})])
    assert coded(info.value) == ("no-plugin", {"plugin": "ghost", "found": []})


def test_no_runs_given(tmp_path):
    plugin = plugin_of(tmp_path, "ana", [block("ana:a", "A", {"vg": "V"})])
    with pytest.raises(Refused) as info:
        analyses.offer_for([plugin], "ana", [])
    assert coded(info.value) == ("no-runs", {})


def test_the_mapping_reasons(tmp_path, project):
    run = make_run(project, "r1", support.sweep(), FET)
    offer, _ = offer_of(tmp_path, {"vg": "V", "ids": "A"}, [run])
    with pytest.raises(ValueError) as info:
        analyses.prepare(offer, [run], {"zz": "vg"})
    assert coded(info.value) == (
        "no-input-column",
        {"column": "zz", "columns": ["vg", "ids"]},
    )
    with pytest.raises(ValueError) as info:
        analyses.prepare(offer, [run], {"vg": "nope"})
    assert coded(info.value) == ("no-run-column", {"run": "r1", "column": "nope"})
    with pytest.raises(ValueError) as info:
        analyses.prepare(offer, [run], {"ids": "elapsed"})
    assert coded(info.value) == (
        "unit-differs",
        {"run": "r1", "column": "elapsed", "unit": "s", "wanted": "A"},
    )


def test_a_column_that_holds_text(tmp_path, project):
    run = make_run(project, "r1", [{"label": "a"}, {"label": "b"}], {"label": "V"})
    offer, _ = offer_of(tmp_path, {"x": "V"}, [run])
    with pytest.raises(ValueError) as info:
        analyses.prepare(offer, [run])
    assert coded(info.value) == ("text-column", {"run": "r1", "column": "label"})


def test_a_run_whose_table_cannot_be_read_is_a_refusal_with_the_readers_words(
    tmp_path, project
):
    run = make_run(project, "r1", support.sweep(3), FET)
    offer, plugin = offer_of(tmp_path, {"vg": "V"}, [run])
    (run / "points.parquet").write_bytes(b"not parquet")
    runner = SimpleNamespace(plugins=[plugin])
    with pytest.raises(Refused) as info:
        analyses.run_analysis(runner, "ana", [run], name=None)
    assert info.value.code in {"unreadable", "os-error"}
    assert info.value.detail["reason"]


def test_table_numbers_codes_the_column_it_cannot_read(tmp_path, project):
    run = make_run(project, "r1", [{"label": "a"}], {"label": "V"})
    data = table.open_run(run).table()
    with pytest.raises(ValueError) as info:
        table.numbers(data, "gone")
    assert coded(info.value) == ("no-column", {"column": "gone"})
