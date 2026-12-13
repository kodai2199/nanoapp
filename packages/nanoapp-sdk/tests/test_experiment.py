"""F1: a plain function marked with @experiment, and every way to mark it wrongly; its check, layout, confirm, plots and maps."""

import dataclasses
import doctest

import pytest

from nanoapp_sdk import (
    Column,
    DeclarationError,
    Layout,
    Map,
    Param,
    Plot,
    experiment,
    kinds,
)
from nanoapp_sdk.declare.experiment import DeclaredExperiment, LayoutError
from nanoapp_sdk.spec import ParamSpec


@experiment(
    name="Transfer curve",
    columns={"vg": "V", "vds": "V", "ids": "A"},
    plots=[("vg", "ids")],
)
def transfer_curve(
    run,
    gate: kinds.SourceMeter,
    drain: kinds.SourceMeter,
    vds: float = Param(0.1, unit="V", min=-1, max=1),
    step: float = Param(0.5, unit="V", min=0.001),
    repeats: int = Param(1, min=1),
):
    return "called"


def test_the_function_is_returned_unchanged_and_carries_its_declaration():
    assert transfer_curve.__name__ == "transfer_curve"
    assert transfer_curve(None, None, None) == "called"
    spec = transfer_curve.__nanoapp__
    assert isinstance(spec, DeclaredExperiment)
    assert spec.spec.kind == "experiment"
    assert spec.spec.name == "Transfer curve"
    assert spec.func is transfer_curve
    assert [(r.name, spec.kinds[r.name]) for r in spec.spec.roles] == [
        ("gate", kinds.SourceMeter),
        ("drain", kinds.SourceMeter),
    ]
    assert spec.spec.units == {"vg": "V", "vds": "V", "ids": "A"}
    assert list(spec.spec.units) == ["vg", "vds", "ids"]
    assert spec.spec.plots == (["vg", "ids"],)
    assert [p.name for p in spec.spec.parameters] == ["vds", "step", "repeats"]
    assert spec.spec.parameters[0] == ParamSpec.from_data(
        {
            "name": "vds",
            "type": "float",
            "unit": "V",
            "default": 0.1,
            "min": -1.0,
            "max": 1.0,
            "label": "Vds",
        }
    )
    assert spec.spec.parameters[2] == ParamSpec.from_data(
        {
            "name": "repeats",
            "type": "int",
            "default": 1,
            "min": 1,
            "label": "Repeats",
        }
    )


def test_an_experiment_needs_neither_instruments_nor_parameters_nor_plots():
    @experiment(name="Count", columns={"n": ""})
    def count(run):
        pass

    spec = count.__nanoapp__
    desc = spec.spec
    assert desc.roles == () and desc.parameters == () and desc.plots == ()


def test_a_kind_written_outside_the_sdk_is_accepted():
    class Thermometer(kinds.Kind):
        methods = ("read_temperature",)

    @experiment(name="Warm up", columns={"t": "K"})
    def warm_up(run, stage: Thermometer):
        pass

    decl = warm_up.__nanoapp__
    assert [(r.name, decl.kinds[r.name]) for r in decl.spec.roles] == [
        ("stage", Thermometer)
    ]


def refused(build):
    with pytest.raises(DeclarationError) as caught:
        build()
    return str(caught.value)


def noop(form):
    return None


def make(**options):
    options = {
        "name": "A",
        "columns": {"x": "V", "y": "A", "z": "", "g": "V"},
    } | options

    @experiment(**options)
    def demo(run):
        pass

    return demo.__nanoapp__


def test_the_message_starts_with_the_file_and_line_of_the_function():
    def build():
        @experiment(name="Bad", columns={"x": ""})
        def bad(run, speed):
            pass

    message = refused(build)
    assert message.startswith("test_experiment.py:")
    line = int(message.split(":")[1].split()[0])
    assert line == build.__code__.co_firstlineno + 2  # the "def bad" line


def test_the_first_argument_must_be_run():
    def build():
        @experiment(name="Bad", columns={"x": ""})
        def bad(gate: kinds.SourceMeter):
            pass

    assert "run" in refused(build)


def test_an_argument_that_is_neither_instrument_nor_parameter_names_the_fix():
    def build():
        @experiment(name="Bad", columns={"x": ""})
        def bad(run, speed):
            pass

    message = refused(build)
    assert "speed" in message
    assert "Param(" in message and "kinds." in message


@pytest.mark.parametrize(
    ("source", "word"),
    [
        ("def bad(run, speed: float = 1.0): pass", "speed"),
        ("def bad(run, speed=Param(1.0)): pass", "speed"),
        ("def bad(run, gate: kinds.SourceMeter = None): pass", "gate"),
        ("def bad(run, gate: kinds.Kind): pass", "gate"),
        ("def bad(run, *more): pass", "more"),
        ("def bad(run, **more): pass", "more"),
        ("def bad(run, speed: float = Param('fast')): pass", "speed"),
    ],
)
def test_wrong_arguments_are_refused_by_name(source, word):
    def build():
        namespace = {"Param": Param, "kinds": kinds}
        exec(source, namespace)
        experiment(name="Bad", columns={"x": ""})(namespace["bad"])

    assert word in refused(build)


@pytest.mark.parametrize(
    ("kwargs", "word"),
    [
        ({"name": "", "columns": {"x": ""}}, "name"),
        ({"name": "Bad", "columns": {}}, "columns"),
        ({"name": "Bad", "columns": ["x"]}, "columns"),
        ({"name": "Bad", "columns": {"x": 3}}, "x"),
        ({"name": "Bad", "columns": {"x": "", "y": ""}, "plots": [("x", "z")]}, "z"),
        ({"name": "Bad", "columns": {"x": "", "y": ""}, "plots": ["xy"]}, "plots"),
    ],
)
def test_wrong_names_columns_and_plots_are_refused(kwargs, word):
    def build():
        @experiment(**kwargs)
        def bad(run):
            pass

    assert word in refused(build)


def test_annotations_written_as_text_are_understood():
    namespace = {"Param": Param, "kinds": kinds, "experiment": experiment}
    exec(
        "from __future__ import annotations\n"
        "@experiment(name='Late', columns={'x': ''})\n"
        "def late(run, gate: kinds.SourceMeter, n: int = Param(2)):\n"
        "    pass\n",
        namespace,
    )
    spec = namespace["late"].__nanoapp__
    assert [(r.name, spec.kinds[r.name]) for r in spec.spec.roles] == [
        ("gate", kinds.SourceMeter)
    ]
    assert spec.spec.parameters == (
        ParamSpec.from_data({"name": "n", "type": "int", "default": 2, "label": "N"}),
    )


def test_in_name_is_stored_as_a_tuple_and_is_empty_by_default():
    @experiment(name="Named", columns={"x": ""}, in_name=["vds", "step"])
    def named(
        run, vds: float = Param(0.1), step: float = Param(0.5), n: int = Param(1)
    ):
        pass

    assert named.__nanoapp__.spec.in_name == ("vds", "step")
    assert transfer_curve.__nanoapp__.spec.in_name == ()


def test_the_reserved_column_elapsed_is_refused_with_a_reason():
    def build():
        @experiment(name="Bad", columns={"x": "", "elapsed": "s"})
        def bad(run):
            pass

    message = refused(build)
    assert "column 'elapsed' is reserved" in message
    assert "choose another name" in message


def test_in_name_must_list_declared_parameters_once():
    def build(in_name):
        @experiment(name="Bad", columns={"x": ""}, in_name=in_name)
        def bad(run, vds: float = Param(0.1), step: float = Param(0.5)):
            pass

    message = refused(lambda: build(("vds", "gate")))
    assert "'gate'" in message and "vds" in message and "step" in message
    assert "twice" in refused(lambda: build(("vds", "vds")))
    assert "in_name" in refused(lambda: build("vds"))


def test_the_docstring_example_is_complete_and_runs():
    doc = experiment.__doc__
    assert (
        "This is all the window needs: the form, the plots, the progress bar and the "
        "log are drawn from it."
    ) in " ".join(doc.split())
    example = doc[doc.index(">>> from nanoapp_sdk import") :]
    for part in (
        "kinds.SourceMeter",
        "unit=",
        "min=",
        "max=",
        "choices=",
        "label=",
        "help=",
        "columns=",
        "plots=",
        "Plot(",
        "in_name=",
        "run.sweep",
        "run.emit",
        "run.progress",
        "run.log",
    ):
        assert part in example, part
    test = doctest.DocTestParser().get_doctest(doc, {}, "experiment", None, 0)
    runner = doctest.DocTestRunner()
    runner.run(test)
    assert runner.tries >= 5 and runner.failures == 0


# --- check, layout, confirm ------------------------------------------------------------


def test_check_layout_and_confirm_are_stored_as_the_callables():
    spec = make(check=noop, confirm=noop)
    assert spec.check is noop and spec.confirm is noop and spec.layout is None
    plain = make()
    assert (plain.check, plain.layout, plain.confirm) == (None, None, None)

    @experiment(name="L", layout=noop, check=noop)
    def laid(run):
        pass

    assert laid.__nanoapp__.layout is noop


def test_a_layout_leaves_columns_and_plots_empty():
    @experiment(name="L", layout=noop)
    def laid(run):
        pass

    spec = laid.__nanoapp__
    assert (spec.spec.columns, spec.spec.plots) == ((), ())
    assert spec.log_columns == frozenset()


@pytest.mark.parametrize("option", ["check", "layout", "confirm"])
@pytest.mark.parametrize(
    "bad", [3, "text", lambda: None, lambda a, b: None, lambda *, form: None]
)
def test_a_callable_must_take_the_form(option, bad):
    options = {option: bad}
    if option != "layout":
        options["columns"] = {"x": ""}

    def build():
        @experiment(name="A", **options)
        def demo(run):
            pass

    message = refused(build)
    assert message.startswith("test_experiment.py:")
    assert option in message and "form" in message


def test_one_of_columns_and_layout_not_both_not_neither():
    def both():
        @experiment(name="A", columns={"x": ""}, layout=noop)
        def demo(run):
            pass

    def neither():
        @experiment(name="A")
        def demo(run):
            pass

    assert "give columns={...} or layout=..., not both" in refused(both)
    assert "give columns={...} or layout=..." in refused(neither)


def test_a_layout_returns_the_plots_so_plots_must_be_empty():
    def build():
        @experiment(name="A", layout=noop, plots=[("x", "y")])
        def demo(run):
            pass

    message = refused(build)
    assert "plots" in message and "layout" in message


# --- plots --------------------------------------------------------------------------------


def test_a_plot_may_have_several_curves_or_a_family():
    several = Plot("x", ["y", "z"])
    assert several.y == ("y", "z")
    assert hash(several) == hash(Plot("x", ("y", "z")))
    family = Plot("x", "y", by="g")
    assert family.by == "g"
    assert repr(Plot("x", "y")) == "Plot(x='x', y='y', log_x=False, log_y=False)"
    assert "by='g'" in repr(family)
    spec = make(plots=[several, family, ("x", "y"), Plot("x", "y", log_y=True)])
    assert spec.spec.plots[0] == {"x": "x", "y": ["y", "z"]}
    assert spec.spec.plots[1] == {"x": "x", "y": "y", "by": "g"}
    assert spec.spec.plots[2] == ["x", "y"]
    assert spec.spec.plots[3] == {"x": "x", "y": "y", "log_y": True}
    assert spec.log_columns == frozenset({"y"})
    with pytest.raises(TypeError):
        Plot("x", "y", "g")


@pytest.mark.parametrize(
    ("plot", "word"),
    [
        (Plot("x", []), "y"),
        (Plot("x", ["y", "y"]), "distinct"),
        (Plot("x", ["y", "nope"]), "nope"),
        (Plot("x", ["y", "z"], by="g"), "by"),
        (Plot("x", "y", by="nope"), "nope"),
        (Plot("x", "y", by="x"), "by"),
        (Plot("x", "y", by=3), "by"),
        (Plot("x", "y", by="y"), "by"),
    ],
)
def test_a_wrong_plot_is_refused(plot, word):
    message = refused(lambda: make(plots=[plot]))
    assert message.startswith("test_experiment.py:")
    assert word in message


def test_a_map_is_declared_with_three_columns_and_a_grid():
    grid = Map("x", "y", "z", xs=[0, 1, 2], ys=(0.5, 1.5), scale="log", label="R")
    assert (grid.xs, grid.ys) == ((0, 1, 2), (0.5, 1.5))
    spec = make(plots=[grid, Map("x", "y", "z")])
    assert spec.spec.plots == (
        {
            "map": True,
            "x": "x",
            "y": "y",
            "z": "z",
            "scale": "log",
            "xs": [0, 1, 2],
            "ys": [0.5, 1.5],
            "label": "R",
        },
        {"map": True, "x": "x", "y": "y", "z": "z"},
    )
    assert Map("x", "y", "z").scale == "linear"
    assert dataclasses.is_dataclass(grid)
    with pytest.raises(TypeError):
        Map("x", "y", "z", [1], [2])


@pytest.mark.parametrize(
    ("grid", "word"),
    [
        (Map("x", "y", "x"), "distinct"),
        (Map("x", "y", "nope"), "nope"),
        (Map("x", "y", "z", scale="cubic"), "scale"),
        (Map("x", "y", "z", xs=[]), "xs"),
        (Map("x", "y", "z", ys=[1, float("nan")]), "ys"),
        (Map("x", "y", "z", xs=["a"]), "xs"),
        (Map("x", "y", "z", xs=[True]), "xs"),
        (Map("x", "y", "z", xs="abc"), "xs"),
    ],
)
def test_a_wrong_map_is_refused(grid, word):
    message = refused(lambda: make(plots=[grid]))
    assert word in message


@pytest.mark.parametrize("grid", [[1, 0.5, 0], [0, 0, 1]], ids=["downward", "flat"])
def test_a_map_grid_that_does_not_increase_says_to_sort_the_values(grid):
    message = refused(lambda: make(plots=[Map("x", "y", "z", xs=grid)]))
    assert "xs" in message and "sorted(set(" in message
    assert "increasing axis" in message and "test_experiment.py:" in message


def test_a_triple_in_plots_says_to_write_map():
    message = refused(lambda: make(plots=[("x", "y", "z")]))
    assert "Map(x, y, z)" in message


# --- Layout -------------------------------------------------------------------------------


def test_a_layout_is_checked_with_the_decorators_code():
    good = Layout(
        {"x": "V", "y": Column("A", label="Y"), "z": ""},
        plots=[("x", "y"), Plot("x", "y", log_y=True), Map("x", "y", "z")],
    )
    checked = good.check()  # normalised: plots become a tuple
    assert checked == Layout(good.columns, tuple(good.plots))
    assert checked.check() == checked
    assert Layout({"x": ""}).plots == ()


@pytest.mark.parametrize(
    ("layout", "word"),
    [
        (Layout({}), "columns"),
        (Layout({"elapsed": "s"}), "elapsed"),
        (Layout({"x": 3}), "unit"),
        (Layout({"x": ""}, plots=[("x", "nope")]), "nope"),
        (Layout({"x": ""}, plots=[("x",)]), "pairs"),
        (Layout({"x": ""}, plots=[("x", "x", "x")]), "Map(x, y, z)"),
        (Layout({"x": ""}, plots=[Plot("x", "x", by="x")]), "by"),
        (Layout({"x": ""}, plots=[Map("x", "x", "x")]), "distinct"),
    ],
)
def test_a_wrong_layout_raises_layout_error_without_the_file_prefix(layout, word):
    with pytest.raises(LayoutError) as caught:
        layout.check()
    message = str(caught.value)
    assert word in message
    assert not message.startswith("test_experiment.py")
    assert isinstance(caught.value, DeclarationError)


def test_the_messages_of_layout_and_decorator_are_the_same_text():
    with pytest.raises(LayoutError) as layout_error:
        Layout({"x": ""}, plots=[("x", "nope")]).check()
    decorator_message = refused(lambda: make(columns={"x": ""}, plots=[("x", "nope")]))
    assert decorator_message.endswith(str(layout_error.value))
