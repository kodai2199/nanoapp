"""M6 (SDK 0.5.0): ``Plot``, a plot that may ask for a log axis, beside the plain pair."""

import dataclasses
import tomllib

import pytest

from nanoapp_sdk import (
    DeclarationError,
    Layout,
    Map,
    Plot,
    experiment,
    manifest,
    testing,
)

PYPROJECT = """\
[project]
name = "demo"
version = "0.1.0"

[tool.nanoapp]
entries = ["demo_plugin:demo"]
"""

CODE = """\
from nanoapp_sdk import Plot, experiment


@experiment(
    name="Demo",
    columns={"vg": "V", "ids": "A", "note": ""},
    plots=[("vg", "ids"), Plot("vg", "ids", log_y=True)],
)
def demo(run):
    run.emit(vg=0.0, ids=1e-9, note="x")
"""


def plugin(tmp_path, code=CODE, toml=PYPROJECT):
    (tmp_path / "demo_plugin.py").write_text(code, encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(toml, encoding="utf-8")
    return tmp_path


def refused(build):
    with pytest.raises(DeclarationError) as caught:
        build()
    return str(caught.value)


# --- the class -------------------------------------------------------------------------


def test_a_plot_compares_by_value_is_frozen_and_has_a_good_repr():
    plot = Plot("vg", "ids", log_y=True)
    assert plot == Plot("vg", "ids", log_y=True)
    assert plot != Plot("vg", "ids")
    assert hash(plot) == hash(Plot("vg", "ids", log_y=True))
    assert (plot.x, plot.y, plot.log_x, plot.log_y) == ("vg", "ids", False, True)
    assert repr(plot) == "Plot(x='vg', y='ids', log_x=False, log_y=True)"
    with pytest.raises(dataclasses.FrozenInstanceError):
        plot.x = "other"


def test_the_log_flags_are_keyword_only():
    with pytest.raises(TypeError):
        Plot("vg", "ids", True)


# --- the decorator ---------------------------------------------------------------------


def test_pairs_and_plots_mix_and_a_plot_without_option_is_the_pair():
    @experiment(
        name="Mixed",
        columns={"a": "", "b": "", "c": ""},
        plots=[("a", "b"), Plot("a", "c"), Plot("b", "c", log_x=True), ["c", "a"]],
    )
    def mixed(run):
        pass

    assert mixed.__nanoapp__.plots == (
        ("a", "b"),
        ("a", "c"),
        Plot("b", "c", log_x=True),
        ("c", "a"),
    )


def test_a_plot_on_an_unknown_column_is_refused_like_a_pair():
    def build():
        @experiment(
            name="Bad", columns={"x": "", "y": ""}, plots=[Plot("x", "z", log_y=True)]
        )
        def bad(run):
            pass

    message = refused(build)
    assert message.startswith("test_plot.py:")
    assert "z" in message and "not in columns" in message
    line = int(message.split(":")[1].split()[0])
    assert line == build.__code__.co_firstlineno + 4  # the "def bad" line


@pytest.mark.parametrize("bad", [["a"], 3, None, ""])
@pytest.mark.parametrize("side", [0, 1])
def test_a_plot_column_must_be_a_non_empty_text_and_the_error_says_where(bad, side):
    pair = ["x", "y"]
    pair[side] = bad

    def build():
        @experiment(name="Bad", columns={"x": "", "y": ""}, plots=[Plot(*pair)])
        def bad_one(run):
            pass

    message = refused(build)
    assert message.startswith("test_plot.py:")
    assert "column name" in message
    line = int(message.split(":")[1].split()[0])
    assert line == build.__code__.co_firstlineno + 2  # the "def bad_one" line


def test_a_log_flag_must_be_true_or_false():
    def build():
        @experiment(
            name="Bad", columns={"x": "", "y": ""}, plots=[Plot("x", "y", log_y="yes")]
        )
        def bad(run):
            pass

    assert "log_y" in refused(build)


@pytest.mark.parametrize("value", ["text", True, False])
def test_a_log_axis_on_a_text_or_bool_value_is_refused(value):
    @experiment(
        name="Log", columns={"x": "V", "y": ""}, plots=[Plot("x", "y", log_y=True)]
    )
    def log(run):
        run.emit(x=1.0, y=value)

    result = testing.run(log)
    assert result.state == "failed"
    assert result.error.type == "TypeError"
    assert "'y'" in result.error.message and "log" in result.error.message


def test_a_log_axis_on_numbers_runs_and_a_text_column_off_the_log_axes_too():
    @experiment(
        name="Log",
        columns={"x": "V", "y": "A", "t": ""},
        plots=[Plot("x", "y", log_y=True)],
    )
    def log(run):
        run.emit(x=1.0, y=2e-9, t="free text")

    assert testing.run(log).state == "done"


@pytest.mark.parametrize(
    "plots",
    [
        [Plot("x", ["a", "b"], log_y=True)],
        [Map("x", "a", "b", scale="log")],
    ],
    ids=["a list y on a log axis", "a log map"],
)
def test_a_dynamic_layout_refuses_text_on_a_log_axis_like_a_static_declaration(plots):
    columns = {"x": "V", "a": "V", "b": "V"}

    @experiment(name="Dyn", layout=lambda form: Layout(columns, plots=plots))
    def dynamic(run):
        run.emit(x=1.0, a=2.0, b="text")

    @experiment(name="Stat", columns=columns, plots=plots)
    def static(run):
        run.emit(x=1.0, a=2.0, b="text")

    dyn, stat = testing.run(dynamic), testing.run(static)
    assert stat.state == "failed" and stat.error.type == "TypeError"
    assert dyn.state == "failed" and dyn.error.type == "TypeError"
    assert dyn.error.message == stat.error.message


# --- the manifest ----------------------------------------------------------------------


def test_a_plot_without_option_is_written_as_the_pair_exactly_as_before():
    @experiment(name="Demo", columns={"x": "", "y": ""}, plots=[Plot("x", "y")])
    def demo(run):
        pass

    assert manifest.describe("m:demo", demo)["plots"] == [["x", "y"]]


def test_a_plot_with_options_is_an_inline_table_of_the_true_flags_only():
    @experiment(
        name="Demo",
        columns={"x": "", "y": ""},
        plots=[("x", "y"), Plot("x", "y", log_y=True), Plot("y", "x", log_x=True)],
    )
    def demo(run):
        pass

    plots = manifest.describe("m:demo", demo)["plots"]
    assert plots == [
        ["x", "y"],
        {"x": "x", "y": "y", "log_y": True},
        {"x": "y", "y": "x", "log_x": True},
    ]
    text = manifest.render([manifest.describe("m:demo", demo)])
    assert (
        'plots = [["x", "y"], { x = "x", y = "y", log_y = true }, '
        '{ x = "y", y = "x", log_x = true }]'
    ) in text.splitlines()
    assert tomllib.loads(text)["tool"]["nanoapp"]["declared"][0]["plots"] == plots


def test_sync_check_and_read_handle_both_forms(tmp_path):
    folder = plugin(tmp_path)
    assert manifest.check(folder)  # nothing generated yet
    assert manifest.sync(folder) is True
    assert manifest.sync(folder) is False
    assert manifest.check(folder) == []
    plots = manifest.read(folder)["declared"][0]["plots"]
    # Read back: a plot without option stays a pair (a list), one with options is a dict.
    assert plots == [["vg", "ids"], {"x": "vg", "y": "ids", "log_y": True}]


def test_check_names_a_plot_that_changed(tmp_path):
    folder = plugin(tmp_path)
    manifest.sync(folder)
    (folder / "demo_plugin.py").write_text(
        CODE.replace("log_y=True", "log_x=True"), encoding="utf-8"
    )
    problems = manifest.check(folder)
    assert any("plots differ" in problem for problem in problems)


def test_a_manifest_written_by_0_4_0_still_reads_and_checks(tmp_path):
    old = (
        "[project]\n"
        'name = "demo"\nversion = "0.1.0"\n\n'
        '[tool.nanoapp]\nentries = ["demo_plugin:demo"]\n\n'
        "# >>> nanoapp: "
        'written by "python -m nanoapp_sdk sync". Do not edit.\n'
        "[[tool.nanoapp.declared]]\n"
        'entry = "demo_plugin:demo"\nkind = "experiment"\nname = "Demo"\n'
        "roles = []\n"
        'columns = [\n  { name = "vg", unit = "V" },\n  { name = "ids", unit = "A" },\n]\n'
        'plots = [["vg", "ids"]]\n'
        "parameters = []\n"
        "# <<< nanoapp\n"
    )
    code = (
        "from nanoapp_sdk import experiment\n\n\n"
        '@experiment(name="Demo", columns={"vg": "V", "ids": "A"}, plots=[("vg", "ids")])\n'
        "def demo(run):\n    pass\n"
    )
    folder = plugin(tmp_path, code=code, toml=old)
    assert manifest.read(folder)["declared"][0]["plots"] == [["vg", "ids"]]
    # format 1 is read as written; since 0.6 the code gives format 2, so it is out of date
    problems = manifest.check(folder)
    assert any("format" in problem for problem in problems)
