"""H2b: an experiment suggests analyses by id; one nobody offers is a note, never a problem."""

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
                support.experiment_block("exp:run", "Run", ("ana:beta", "own")),
                analysis("exp:own", "Own"),
            ],
        ),
    )
    assert [(p.problem, p.notes) for p in found] == [(None, ()), (None, ())]
    offered = analyses.offers(found, [support.record_of({"vg": "V"})])
    assert [(o.ref, o.suggested) for o in offered] == [
        ("ana:ana:beta", True),
        ("exp:exp:own", True),
        ("ana:ana:alpha", False),
    ]


def test_the_name_is_the_function_name_not_the_display_name(tmp_path):
    found = folder_of(
        tmp_path,
        ("ana", [analysis("ana:alpha", "Beta")]),
        ("exp", [support.experiment_block("exp:run", "Run", ("ana:Beta",))]),
    )
    assert "ana:Beta" in by_name(found)["exp"].notes[0]
    assert not any(o.suggested for o in analyses.offers(found, RUNS))


def test_an_unknown_name_in_an_installed_plugin_is_a_note_with_the_nearest_name(
    tmp_path,
):
    found = folder_of(
        tmp_path,
        ("ana", [analysis("ana:alpha", "Alpha")]),
        ("exp", [support.experiment_block("exp:run", "Run", ("ana:alpa",))]),
    )
    plugin = by_name(found)["exp"]
    assert plugin.problem is None and len(plugin.entries) == 1
    (note,) = plugin.notes
    assert "ana:alpa" in note and "'ana:alpha'" in note
    assert by_name(found)["ana"].notes == ()
    assert not any(o.suggested for o in analyses.offers(found, RUNS))


def test_a_plugin_that_is_not_installed_is_a_note_naming_it(tmp_path):
    found = folder_of(
        tmp_path,
        (
            "exp",
            [support.experiment_block("exp:run", "Run", ("gone:alpha", "own"))],
        ),
    )
    plugin = by_name(found)["exp"]
    assert plugin.problem is None and len(plugin.entries) == 1
    assert "'gone'" in plugin.notes[0] and "not installed" in plugin.notes[0]
    # the same-plugin name that is not there is a note too, never a problem
    assert "'exp'" in plugin.notes[1]


def test_the_name_of_something_that_is_no_analysis_is_a_note(tmp_path):
    found = folder_of(
        tmp_path,
        (
            "exp",
            [
                support.experiment_block("exp:run", "Run", ("other",)),
                support.experiment_block("exp:other", "Other"),
            ],
        ),
    )
    plugin = by_name(found)["exp"]
    assert plugin.problem is None and len(plugin.notes) == 1


def test_the_suggestions_that_resolve_still_come_first_beside_one_that_does_not(
    tmp_path,
):
    found = folder_of(
        tmp_path,
        ("ana", [analysis("ana:alpha", "Alpha"), analysis("ana:beta", "Beta")]),
        (
            "exp",
            [support.experiment_block("exp:run", "Run", ("gone:x", "ana:beta"))],
        ),
    )
    offered = analyses.offers(found, RUNS)
    assert [(o.ref, o.suggested) for o in offered] == [
        ("ana:ana:beta", True),
        ("ana:ana:alpha", False),
    ]


def test_an_experiment_without_suggestions_has_no_note(tmp_path):
    found = folder_of(tmp_path, ("exp", [support.experiment_block("exp:run", "Run")]))
    assert by_name(found)["exp"].problem is None
    assert by_name(found)["exp"].notes == ()


def test_transfer_curve_alone_is_usable_and_its_runs_are_offered_no_missing_suggestion(
    tmp_path,
):
    folder = tmp_path / "plugins" / "transfer-curve"
    folder.mkdir(parents=True)
    source = support.REAL_PLUGINS / "transfer-curve" / "pyproject.toml"
    (folder / "pyproject.toml").write_bytes(source.read_bytes())
    (plugin,) = plugins.find([tmp_path / "plugins"])
    assert plugin.problem is None and len(plugin.entries) == 1
    assert len(plugin.notes) == 3 and all("'fet-analyses'" in n for n in plugin.notes)
    run = support.record_of(
        {"vg": "V", "ids": "A"},
        experiment=("transfer-curve", "transfer_curve:transfer_curve"),
    )
    assert analyses.offers([plugin], [run]) == []
