"""A plugin with only analyses: its own kind of entry, never a driver, never an experiment."""

import sys
import threading

from nanoapp_core import experiments, plugins, search
from nanoapp_sdk.spec import FORMAT
from nanoapp_sdk.tooling import manifest

BLOCK = {
    "entry": "ana:fit",
    "kind": "analysis",
    "format": FORMAT,
    "name": {"en": "Fit", "it": "Adattamento"},
    "runs": {
        "argument": "runs",
        "min": 1,
        "columns": {"vg": "V", "vds": {"unit": "V", "optional": True}},
    },
    "columns": [{"name": "run", "unit": ""}, {"name": "vth", "unit": "V"}],
    "plots": [{"x": "run", "y": "vth"}, ["run", "vth"]],
    "parameters": [{"name": "window", "type": "int", "default": 5}],
}


def analysis_only(tmp_path):
    folder = tmp_path / "ana"
    folder.mkdir()
    (folder / "pyproject.toml").write_text(
        '[project]\nname = "ana"\nversion = "1.0"\n\n[tool.nanoapp]\n'
        f'entries = ["ana:fit"]\n\n{manifest.render([BLOCK])}'
    )
    (plugin,) = plugins.find([tmp_path])
    return plugin


def test_an_analysis_only_plugin_is_usable_and_lists_its_analyses(tmp_path):
    plugin = analysis_only(tmp_path)
    assert plugin.problem is None
    assert [(e.ref, e.kind) for e in plugin.entries] == [("ana:fit", "analysis")]
    (decl,) = plugin.analyses
    assert decl.entry == "ana:fit"
    assert decl.name == {"en": "Fit", "it": "Adattamento"}
    assert decl.runs.argument == "runs"
    assert (decl.runs.min, decl.runs.max) == (1, None)
    assert dict(decl.runs.columns) == {"vg": "V", "vds": "V"}
    assert decl.runs.optional == ("vds",)
    assert [(c.name, c.unit) for c in decl.columns] == [("run", ""), ("vth", "V")]
    assert len(decl.plots) == 2
    assert [p.name for p in decl.parameters] == ["window"]


def test_an_analysis_only_plugin_is_not_a_driver_and_is_never_searched(tmp_path):
    plugin = analysis_only(tmp_path)
    assert search.drivers([plugin], simulated=True) == []
    started = []
    ended = threading.Event()
    found = search.Search(
        [plugin],
        simulated=True,
        on_found=started.append,
        on_searched=started.append,
        on_done=ended.set,
        on_preparing=started.append,
        timeout=5.0,
        env={"offline": True, "python": sys.executable},
    )
    found.start()
    try:
        assert ended.wait(10)
        assert found.wait(10)
    finally:
        found.cancel()
    assert started == []


def test_an_analysis_only_plugin_is_not_an_experiment(tmp_path):
    analysis_only(tmp_path)
    assert experiments.offers([tmp_path], None, prepared=lambda name: True) == []


def test_a_malformed_analysis_block_makes_the_plugin_unusable(tmp_path):
    bad = dict(BLOCK, runs={"argument": "runs"})
    folder = tmp_path / "ana"
    folder.mkdir()
    (folder / "pyproject.toml").write_text(
        '[project]\nname = "ana"\nversion = "1.0"\n\n[tool.nanoapp]\n'
        f'entries = ["ana:fit"]\n\n{manifest.render([bad])}'
    )
    (plugin,) = plugins.find([tmp_path])
    assert (
        plugin.problem is not None and "runs columns" in plugin.problem.facts["detail"]
    )
