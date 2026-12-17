"""``leg=``: the column that tells which leg of a sweep a point belongs to ("up" or "back")."""

import pytest

from nanoapp_sdk import Layout, Map, Plot, experiment
from nanoapp_sdk.declare.experiment import _plot_block
from sdk_support import refused

COLUMNS = {"vg": "V", "vds": "V", "ids": "A", "leg": ""}


def declared(*plots):
    @experiment(name="Legs", columns=COLUMNS, plots=list(plots))
    def legs(run):
        pass

    return legs.__nanoapp__.spec.plots


def test_a_plot_and_a_map_name_their_leg_column_in_the_manifest_form():
    assert declared(
        Plot("vg", "ids", leg="leg"), Map("vds", "vg", "ids", leg="leg")
    ) == (
        {"x": "vg", "y": "ids", "leg": "leg"},
        {"map": True, "x": "vds", "y": "vg", "z": "ids", "leg": "leg"},
    )


def test_a_plot_without_a_leg_is_as_it_was():
    assert _plot_block(Plot("vg", "ids")) == {"x": "vg", "y": "ids"}
    assert Plot("vg", "ids").leg is None and Map("vds", "vg", "ids").leg is None
    assert "leg" not in repr(Plot("vg", "ids"))
    assert repr(Plot("vg", "ids", leg="leg")).endswith(", leg='leg')")


def test_the_same_plot_for_each_leg_choice_is_not_a_duplicate_but_twice_is():
    assert len(declared(Plot("vg", "ids"), Plot("vg", "ids", leg="leg"))) == 2
    message = refused(
        lambda: declared(Plot("vg", "ids", leg="leg"), Plot("vg", "ids", leg="leg"))
    )
    assert "listed twice" in message


@pytest.mark.parametrize("bad", ["", 3, True, "nope", "vg", "ids"])
@pytest.mark.parametrize("make", [Plot, Map])
def test_a_leg_is_a_column_other_than_the_plots_own(bad, make):
    plot = (
        make("vg", "ids", leg=bad)
        if make is Plot
        else make("vds", "vg", "ids", leg=bad)
    )
    message = refused(lambda: declared(plot))
    assert "leg" in message


def test_a_layout_checks_a_leg_like_a_declaration():
    assert (
        Layout(COLUMNS, plots=[Plot("vg", "ids", leg="leg")]).check().plots[0].leg
        == "leg"
    )
    with pytest.raises(Exception, match="leg"):
        Layout(COLUMNS, plots=[Plot("vg", "ids", leg="gone")]).check()
