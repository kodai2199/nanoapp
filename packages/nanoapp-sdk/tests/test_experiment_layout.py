"""M6.4 F5, F6, F9, map, R9b: check, layout and confirm, plots with curves and maps, Layout."""

import dataclasses

import pytest

from nanoapp_sdk import (
    Column,
    DeclarationError,
    Layout,
    Map,
    Plot,
    experiment,
)
from nanoapp_sdk.declare.experiment import LayoutError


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
    assert (spec.columns, spec.column_labels, spec.plots) == ({}, {}, ())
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
    assert message.startswith("test_experiment_layout.py:")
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
    assert spec.plots[0] == several and spec.plots[1] == family
    assert spec.plots[2] == ("x", "y")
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
    assert message.startswith("test_experiment_layout.py:")
    assert word in message


def test_a_map_is_declared_with_three_columns_and_a_grid():
    grid = Map("x", "y", "z", xs=[0, 1, 2], ys=(0.5, 1.5), scale="log", label="R")
    assert (grid.xs, grid.ys) == ((0, 1, 2), (0.5, 1.5))
    spec = make(plots=[grid, Map("x", "y", "z")])
    assert spec.plots == (grid, Map("x", "y", "z"))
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
    assert "increasing axis" in message and "test_experiment_layout.py:" in message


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
    assert not message.startswith("test_experiment_layout.py")
    assert isinstance(caught.value, DeclarationError)


def test_the_messages_of_layout_and_decorator_are_the_same_text():
    with pytest.raises(LayoutError) as layout_error:
        Layout({"x": ""}, plots=[("x", "nope")]).check()
    decorator_message = refused(lambda: make(columns={"x": ""}, plots=[("x", "nope")]))
    assert decorator_message.endswith(str(layout_error.value))
