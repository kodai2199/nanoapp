"""Review fixes: log columns, a normalised Layout, plot and map rules, role mistakes."""

import typing

import pytest

from nanoapp_sdk import (
    Column,
    DeclarationError,
    Layout,
    LayoutError,
    Map,
    Plot,
    Role,
    Roles,
    experiment,
    kinds,
)
from nanoapp_sdk.declare.experiment import RoleSpec


def refused(build):
    with pytest.raises(DeclarationError) as caught:
        build()
    return str(caught.value)


def make(**options):
    options = {
        "name": "A",
        "columns": {"x": "V", "y": "A", "z": "A", "g": "V"},
    } | options

    @experiment(**options)
    def demo(run):
        pass

    return demo.__nanoapp__


# --- 1: log columns ------------------------------------------------------------------------


def test_log_columns_hold_every_curve_of_a_list_y():
    spec = make(plots=[Plot("x", ["y", "z"], log_y=True)])
    assert spec.log_columns == {"y", "z"}


def test_log_columns_hold_x_y_and_the_z_of_a_log_map_but_not_a_symmetric_one():
    assert make(plots=[Plot("x", "y", log_x=True)]).log_columns == {"x"}
    assert make(plots=[Map("x", "y", "z", scale="log")]).log_columns == {"z"}
    assert make(plots=[Map("x", "y", "z", scale="symmetric")]).log_columns == set()
    assert make(plots=[Map("x", "y", "z")]).log_columns == set()
    assert make(plots=[("x", "y")]).log_columns == set()


def test_log_columns_of_a_layout_follow_the_same_rule():
    from nanoapp_sdk.declare.experiment import log_columns_of

    plots = (
        Layout(
            {"x": "V", "y": "A", "z": "A"},
            plots=[Plot("x", ["y", "z"], log_y=True), Map("x", "y", "z", scale="log")],
        )
        .check()
        .plots
    )
    assert log_columns_of(plots) == {"y", "z"}


# --- 2: a normalised, hashable Layout --------------------------------------------------------


def test_layout_check_returns_the_shapes_the_decorator_stores():
    checked = Layout(
        {"x": "V", "y": Column("A", label={"en": "Y", "it": "Y"}), "z": "A"},
        plots=[
            ["x", "z"],
            Plot("x", "y"),
            Plot("x", "y", log_y=True),
            Map("x", "y", "z"),
        ],
    ).check()
    assert isinstance(checked, Layout)
    assert checked.columns == {
        "x": "V",
        "y": Column("A", label={"en": "Y", "it": "Y"}),
        "z": "A",
    }
    assert checked.plots == (
        ("x", "z"),
        ("x", "y"),
        Plot("x", "y", log_y=True),
        Map("x", "y", "z"),
    )
    assert checked.check() == checked


def test_layout_check_with_plain_input_gives_tuple_plots():
    checked = Layout({"x": "V", "y": "A"}, plots=[("x", "y")]).check()
    assert checked.columns == {"x": "V", "y": "A"}
    assert checked.plots == (("x", "y"),)
    assert Layout({"x": "V"}).check().plots == ()


def test_layout_map_and_column_hash_do_not_raise():
    layout = Layout(
        {"x": "V", "y": Column("A", label={"en": "Y"}), "z": ""},
        plots=[Map("x", "y", "z", label={"en": "R"}), Plot("x", ["y", "z"])],
    )
    assert isinstance(hash(layout), int)
    assert hash(layout.check()) == hash(layout.check())
    assert hash(Map("x", "y", "z", label={"en": "a"})) == hash(
        Map("x", "y", "z", label={"en": "a"})
    )
    assert hash(Column("A", label={"en": "a"})) == hash(Column("A", label={"en": "a"}))
    assert len({Map("x", "y", "z", xs=[1, 2]), Map("x", "y", "z", xs=(1, 2))}) == 1


# --- 3 is in test_experiment_annotations.py ------------------------------------------------


# --- 4: plots and maps -----------------------------------------------------------------------


def test_a_nested_list_y_is_refused():
    message = refused(lambda: make(plots=[Plot("x", [["y"]])]))
    assert "plot" in message and "y" in message and "column name" in message


def test_x_inside_a_list_y_is_refused():
    message = refused(lambda: make(plots=[Plot("x", ["x", "y"])]))
    assert "'x'" in message and "list" in message


@pytest.mark.parametrize("axis", ["xs", "ys"])
@pytest.mark.parametrize("grid", [[0, 0, 1], [1, 0], [0, 1, 1]])
def test_a_map_grid_must_increase_strictly(axis, grid):
    message = refused(lambda: make(plots=[Map("x", "y", "z", **{axis: grid})]))
    assert axis in message and "increas" in message


def test_a_map_grid_that_increases_is_kept():
    spec = make(plots=[Map("x", "y", "z", xs=[-1, 0, 0.5], ys=(1, 2))])
    assert spec.plots[0].xs == (-1, 0, 0.5)


def test_a_map_label_must_not_be_empty():
    message = refused(lambda: make(plots=[Map("x", "y", "z", label="")]))
    assert "label" in message


def test_two_identical_plots_or_maps_are_refused():
    twice = refused(lambda: make(plots=[Map("x", "y", "z"), Map("x", "y", "z")]))
    assert "twice" in twice and "map" in twice
    pairs = refused(lambda: make(plots=[("x", "y"), Plot("x", "y")]))
    assert "twice" in pairs and "plot" in pairs
    logs = refused(
        lambda: make(plots=[Plot("x", "y", log_y=True), Plot("x", "y", log_y=True)])
    )
    assert "twice" in logs
    make(
        plots=[("x", "y"), Plot("x", "y", log_y=True), Map("x", "y", "z", scale="log")]
    )
    make(plots=[Map("x", "y", "z"), Map("x", "y", "z", scale="log")])


def test_a_layout_refuses_the_same_things():
    with pytest.raises(LayoutError):
        Layout({"x": "", "y": ""}, plots=[("x", "y"), ("x", "y")]).check()
    with pytest.raises(LayoutError):
        Layout({"x": "", "y": ""}, plots=[Plot("x", ["x", "y"])]).check()


# --- 5: role mistakes ------------------------------------------------------------------------


def test_an_optional_plain_type_gets_the_param_message():
    def one(run, x: float = 1.0):
        pass

    def two(run, x: int | None = None):
        pass

    def three(run, x: typing.Optional[str] = None):
        pass

    base = refused(lambda: experiment(name="A", columns={"x": ""})(one))
    for other in (two, three):
        message = refused(lambda: experiment(name="A", columns={"x": ""})(other))
        assert "Param(" in message and "usable kind" not in message
        assert message.split(": ", 1)[1] == base.split(": ", 1)[1]


def test_a_role_label_must_not_be_empty():
    def one(run, gate: kinds.SourceMeter = Role(label="")):
        pass

    def many(run, gates: list[kinds.SourceMeter] = Roles(label="")):
        pass

    for build in (one, many):
        message = refused(lambda: experiment(name="A", columns={"x": ""})(build))
        assert "label" in message


def test_roles_max_zero_is_refused_and_max_one_is_fine():
    def zero(run, gates: list[kinds.SourceMeter] = Roles(max=0)):
        pass

    def one(run, gates: list[kinds.SourceMeter] = Roles(max=1)):
        pass

    message = refused(lambda: experiment(name="A", columns={"x": ""})(zero))
    assert "max" in message and "1" in message
    experiment(name="A", columns={"x": ""})(one)


def test_annotated_gets_a_clear_message():
    def one(run, gate: typing.Annotated[kinds.SourceMeter, "x"]):
        pass

    message = refused(lambda: experiment(name="A", columns={"x": ""})(one))
    assert "Annotated" in message and "'gate'" in message and "Role(" in message


# --- 8: a role equals a pair only when it is one -------------------------------------------


def test_only_a_one_role_equals_a_name_kind_pair():
    one = RoleSpec(name="a", kind=kinds.SourceMeter, shape="one")
    optional = RoleSpec(name="a", kind=kinds.SourceMeter, shape="optional")
    listed = RoleSpec(name="a", kind=kinds.SourceMeter, shape="list", max=2)
    assert one == ("a", kinds.SourceMeter)
    assert optional != ("a", kinds.SourceMeter)
    assert listed != ("a", kinds.SourceMeter)
    assert tuple(optional) == ("a", kinds.SourceMeter)
    assert one != optional
