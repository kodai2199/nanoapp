"""H2b: an experiment suggests analyses by id; an id nobody offers is a plugin problem."""

import importlib.util
from pathlib import Path

from nanoapp_core import analyses, plugins

_spec = importlib.util.spec_from_file_location(
    "analyses_support", Path(__file__).with_name("analyses_support.py")
)
support = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(support)

RUNS = [support.record_of({"vg": "V"})]


def analysis(ref, name):
    return support.analysis_block(ref, name, {"vg": "V"})


def folder_of(tmp_path, *made):
    """The plugins of `made` (name, blocks) written in one folder, and what `find` gives."""
    for name, blocks in made:
        try:
            support.plugin_of(tmp_path, name, blocks)
        except AssertionError:
            pass  # a plugin with a problem is what some tests look for
    return plugins.find([tmp_path / "plugins"])


def by_name(found):
    return {p.name: p for p in found}


def test_an_id_names_an_analysis_of_another_plugin_or_of_the_same_one(tmp_path):
    found = folder_of(
        tmp_path,
        ("ana", [analysis("ana:alpha", "Alpha"), analysis("ana:beta", "Beta")]),
        (
            "exp",
            [
                support.experiment_block("exp:run", "Run", ("ana:ana:beta", "exp:own")),
                analysis("exp:own", "Own"),
            ],
        ),
    )
    assert [p.problem for p in found] == [None, None]
    offered = analyses.offers(found, [support.record_of({"vg": "V"})])
    assert [(o.ref, o.suggested) for o in offered] == [
        ("ana:ana:beta", True),
        ("exp:exp:own", True),
        ("ana:ana:alpha", False),
    ]


def test_a_suggestion_is_no_longer_found_by_display_name(tmp_path):
    ana = support.plugin_of(tmp_path, "ana", [analysis("ana:alpha", "Alpha")])
    # the suggestion reads as an id of a plugin that is not there, not as a name
    found = folder_of(
        tmp_path, ("exp", [support.experiment_block("exp:run", "Run", ("exp:Alpha",))])
    )
    assert by_name(found)["exp"].problem is not None
    assert not any(o.suggested for o in analyses.offers([ana], RUNS))


def test_an_unknown_id_is_a_plugin_problem_at_discovery_with_the_nearest_id(tmp_path):
    found = folder_of(
        tmp_path,
        ("ana", [analysis("ana:alpha", "Alpha")]),
        ("exp", [support.experiment_block("exp:run", "Run", ("ana:ana:alpa",))]),
    )
    plugin = by_name(found)["exp"]
    assert plugin.problem is not None
    assert "ana:ana:alpa" in plugin.problem and "ana:ana:alpha" in plugin.problem
    assert plugin.entries == ()
    assert by_name(found)["ana"].problem is None


def test_an_id_of_a_plugin_that_is_not_installed_is_a_plugin_problem(tmp_path):
    found = folder_of(
        tmp_path,
        ("exp", [support.experiment_block("exp:run", "Run", ("gone:gone:alpha",))]),
    )
    assert "gone:gone:alpha" in by_name(found)["exp"].problem


def test_the_id_of_something_that_is_no_analysis_is_a_plugin_problem(tmp_path):
    found = folder_of(
        tmp_path,
        (
            "exp",
            [
                support.experiment_block("exp:run", "Run", ("exp:other",)),
                support.experiment_block("exp:other", "Other"),
            ],
        ),
    )
    assert "exp:other" in by_name(found)["exp"].problem


def test_an_experiment_without_suggestions_is_never_a_problem(tmp_path):
    found = folder_of(tmp_path, ("exp", [support.experiment_block("exp:run", "Run")]))
    assert by_name(found)["exp"].problem is None
