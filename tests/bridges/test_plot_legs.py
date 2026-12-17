"""A plot that names a leg column is built once for each leg, and each takes its leg's points only."""

from __future__ import annotations

from typing import Any

from nanoapp_core.plotmodel import plot_spec

from nanoapp.plot import built_plots

LABELS = {"vg": "V_g", "vds": "V_ds", "ids": "i_ds", "leg": "leg"}
UNITS = {"vg": "V", "vds": "V", "ids": "A", "leg": ""}
ROWS = [
    {"vds": 0.0, "vg": 0.0, "ids": 1.0, "leg": "up"},
    {"vds": 1.0, "vg": 0.0, "ids": 2.0, "leg": "up"},
    {"vds": 1.0, "vg": 0.0, "ids": 3.0, "leg": "back"},
    {"vds": 0.0, "vg": 0.0, "ids": 4.0, "leg": "back"},
]
LINES = {"x": "vds", "y": "ids", "by": "vg", "leg": "leg"}
MAP = {"map": True, "x": "vds", "y": "vg", "z": "ids", "leg": "leg"}


def build(plot: dict, parent: Any) -> list:
    spec = plot_spec(plot)
    assert spec is not None
    return built_plots(spec, LABELS, UNITS, "en", parent)


def test_a_plot_with_a_leg_is_two_entries_one_for_each_leg(qapp: Any) -> None:
    both = build(LINES, qapp)
    assert [b.entry()["leg"] for b in both] == ["up", "back"]
    (only,) = build({"x": "vds", "y": "ids"}, qapp)
    assert only.entry()["leg"] == ""  # no leg: drawn whatever the choice


def test_each_leg_draws_only_its_points_and_the_run_is_legged_once_a_leg_comes(
    qapp: Any,
) -> None:
    up, back = build(LINES, qapp)
    assert not up.entry()["legged"]
    for built in (up, back):
        built.append_rows(ROWS)
        built.flush()
    assert up.entry()["legged"] and back.entry()["legged"]
    curves = [
        sum(s["feed"].count for s in built.entry()["series"]) for built in (up, back)
    ]
    assert curves == [2, 2]


def test_a_run_without_legs_is_drawn_whole_by_the_up_plot(qapp: Any) -> None:
    up, back = build(LINES, qapp)
    rows = [{k: v for k, v in r.items() if k != "leg"} for r in ROWS]
    for built in (up, back):
        built.append_rows(rows)
    assert not up.entry()["legged"] and not back.entry()["legged"]
    assert sum(s["feed"].count for s in up.entry()["series"]) == 4
    assert sum(s["feed"].count for s in back.entry()["series"]) == 0


def test_a_saved_run_by_columns_and_a_map_follow_the_same_rule(qapp: Any) -> None:
    columns = {k: [r[k] for r in ROWS] for k in ROWS[0]}
    up, back = build(MAP, qapp)
    for built in (up, back):
        built.append_columns(columns)
        built.flush()
    assert up.entry()["legged"] and up.map.filled == 2 and back.map.filled == 2
