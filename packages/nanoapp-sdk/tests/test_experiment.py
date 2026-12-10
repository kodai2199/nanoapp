"""F1: a plain function marked with @experiment, and every way to mark it wrongly."""

import doctest

import pytest

from nanoapp_sdk import DeclarationError, Param, experiment, kinds
from nanoapp_sdk.declare.experiment import ExperimentSpec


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
    assert isinstance(spec, ExperimentSpec)
    assert spec.kind == "experiment"
    assert spec.name == "Transfer curve"
    assert spec.func is transfer_curve
    assert spec.roles == (("gate", kinds.SourceMeter), ("drain", kinds.SourceMeter))
    assert spec.columns == {"vg": "V", "vds": "V", "ids": "A"}
    assert list(spec.columns) == ["vg", "vds", "ids"]
    assert spec.plots == (("vg", "ids"),)
    assert [p["name"] for p in spec.parameters] == ["vds", "step", "repeats"]
    assert spec.parameters[0] == {
        "name": "vds",
        "type": "float",
        "unit": "V",
        "default": 0.1,
        "min": -1.0,
        "max": 1.0,
        "label": "Vds",
    }
    assert spec.parameters[2] == {
        "name": "repeats",
        "type": "int",
        "default": 1,
        "min": 1,
        "label": "Repeats",
    }


def test_an_experiment_needs_neither_instruments_nor_parameters_nor_plots():
    @experiment(name="Count", columns={"n": ""})
    def count(run):
        pass

    spec = count.__nanoapp__
    assert spec.roles == () and spec.parameters == () and spec.plots == ()


def test_a_kind_written_outside_the_sdk_is_accepted():
    class Thermometer(kinds.Kind):
        methods = ("read_temperature",)

    @experiment(name="Warm up", columns={"t": "K"})
    def warm_up(run, stage: Thermometer):
        pass

    assert warm_up.__nanoapp__.roles == (("stage", Thermometer),)


def refused(build):
    with pytest.raises(DeclarationError) as caught:
        build()
    return str(caught.value)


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


def test_a_plot_of_three_columns_says_that_maps_come_later():
    def build():
        @experiment(
            name="Map", columns={"x": "", "y": "", "z": ""}, plots=[("x", "y", "z")]
        )
        def bad(run):
            pass

    assert "map" in refused(build).lower()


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
    assert spec.roles == (("gate", kinds.SourceMeter),)
    assert spec.parameters == (
        {"name": "n", "type": "int", "default": 2, "label": "N"},
    )


def test_in_name_is_stored_as_a_tuple_and_is_empty_by_default():
    @experiment(name="Named", columns={"x": ""}, in_name=["vds", "step"])
    def named(
        run, vds: float = Param(0.1), step: float = Param(0.5), n: int = Param(1)
    ):
        pass

    assert named.__nanoapp__.in_name == ("vds", "step")
    assert transfer_curve.__nanoapp__.in_name == ()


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
