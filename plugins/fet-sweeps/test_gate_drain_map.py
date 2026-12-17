from pathlib import Path

import pytest
from nanoapp_sdk import testing
from nanoapp_sdk.manifest import Manifest

from fet_sweeps import MAX_POINTS, gate_drain_map

GRID = {
    "vg_start": 0,
    "vg_stop": 2,
    "vg_step": 1,
    "vds_start": 0,
    "vds_stop": 1,
    "vds_step": 0.25,
    "settle": 0,
    "line_settle": 0,
}
VDS = [0.0, 0.25, 0.5, 0.75, 1.0]


def run_map(**params):
    smu = testing.SimSourceMeter(noise=0)
    roles = {"gate": (smu, "a"), "drain": (smu, "b")}
    limits = params.pop("limits", None)
    handle = testing.start(
        gate_drain_map, params={**GRID, **params}, roles=roles, limits=limits
    )
    return smu, handle.wait()


@pytest.mark.parametrize("lines", ["raster", "serpentine"])
def test_every_point_of_the_grid_is_recorded_once(lines):
    _smu, result = run_map(lines=lines)
    assert result.state == "done"
    assert len(result.points) == 15
    assert {(p["vg"], p["vds"]) for p in result.points} == {
        (vg, vds) for vg in (0.0, 1.0, 2.0) for vds in VDS
    }
    assert set(result.points[0]) == {"vg", "vds", "ids", "ig", "line", "leg"}
    assert [p["line"] for p in result.points] == [n // 5 for n in range(15)]
    assert result.progress == (15, 15)


def test_the_gate_is_the_outer_axis_and_a_raster_sweeps_every_line_the_same_way():
    _smu, result = run_map(lines="raster")
    assert [p["vg"] for p in result.points] == [
        vg for vg in (0.0, 1.0, 2.0) for _ in VDS
    ]
    for line in range(3):
        assert [p["vds"] for p in result.points[line * 5 : line * 5 + 5]] == VDS


def test_a_serpentine_turns_the_drain_round_on_every_second_line():
    _smu, result = run_map(lines="serpentine")
    lines = [[p["vds"] for p in result.points[n * 5 : n * 5 + 5]] for n in range(3)]
    assert lines == [VDS, VDS[::-1], VDS]


def test_a_serpentine_keeps_the_same_cells_when_the_last_step_is_short():
    _smu, result = run_map(lines="serpentine", vds_step=0.4)
    forward = [p["vds"] for p in result.points if p["line"] == 0]
    backward = [p["vds"] for p in result.points if p["line"] == 1]
    assert forward == [0.0, 0.4, 0.8, 1.0]
    assert backward == forward[::-1]


def drain_voltages(smu):
    return [volts for channel, volts in smu.history if channel == "b"]


def test_a_raster_walks_the_drain_back_under_its_limits():
    smu, result = run_map(lines="raster", limits={"drain": {"max_step": 0.25}})
    assert result.state == "done"
    seen = drain_voltages(smu)
    jumps = [abs(b - a) for a, b in zip([0.0] + seen, seen)]
    assert max(jumps) <= 0.25 + 1e-9
    # it did walk back: 1.0 down to 0.0 between lines, one step at a time
    assert seen.count(0.0) >= 3


def test_without_limits_the_raster_walk_back_is_one_set_to_the_start():
    smu, _result = run_map(lines="raster")
    seen = drain_voltages(smu)
    assert seen[:7] == [0.0, 0.25, 0.5, 0.75, 1.0, 0.0, 0.0]


def test_a_serpentine_never_walks_the_drain_back():
    smu, result = run_map(lines="serpentine", limits={"drain": {"max_step": 0.25}})
    assert result.state == "done"
    seen = drain_voltages(smu)
    assert max(abs(b - a) for a, b in zip([0.0] + seen, seen)) <= 0.25 + 1e-9
    # no line starts over: the drain only goes 0 -> 1 -> 0 -> 1, then home
    assert seen[:5] == VDS and seen[5:10] == VDS[::-1]
    assert len([v for a, v in zip(seen, seen[1:]) if v == 0.0 and a != 0.0]) == 2


@pytest.mark.parametrize("lines", ["raster", "serpentine"])
def test_stop_ends_the_map_within_one_point_and_leaves_channels_as_declared(lines):
    smu = testing.SimSourceMeter(noise=0)
    roles = {"gate": (smu, "a"), "drain": (smu, "b")}
    result = testing.start(
        gate_drain_map,
        params={**GRID, "lines": lines},
        roles=roles,
        stop_after=7,
        at_end={"gate": "keep"},
    ).wait()
    assert result.state == "stopped"
    assert 7 <= len(result.points) <= 8
    assert smu.voltages["a"] == 1.0  # the gate is kept at its line
    assert smu.voltages["b"] == 0.0  # the drain goes to zero
    assert result.kept["gate"]["value"] == 1.0


def test_by_default_stop_leaves_both_channels_at_zero():
    smu = testing.SimSourceMeter(noise=0)
    roles = {"gate": (smu, "a"), "drain": (smu, "b")}
    result = testing.start(
        gate_drain_map, params=GRID, roles=roles, stop_after=7
    ).wait()
    assert result.state == "stopped"
    assert smu.voltages == {"a": 0.0, "b": 0.0, "c": 0.0}


def points_of(vg, vds):
    return {
        "vg_start": 0,
        "vg_stop": vg - 1,
        "vg_step": 1,
        "vds_start": 0,
        "vds_stop": vds - 1,
        "vds_step": 1,
    }


def test_a_map_of_exactly_the_most_points_is_accepted():
    assert MAX_POINTS == 4_000_000
    assert testing.check(gate_drain_map, params=points_of(2000, 2000)) == []


def test_a_bigger_map_is_refused_saying_how_many_points_it_has():
    [problem] = testing.check(gate_drain_map, params=points_of(2001, 2000))
    assert problem["field"] == "vds_step"
    assert "4002000 points" in problem["message"]["en"]
    assert "4000000" in problem["message"]["en"]
    assert "4002000 punti" in problem["message"]["it"]


def test_a_refused_map_starts_no_run_and_touches_no_instrument():
    smu = testing.SimSourceMeter(noise=0)
    roles = {"gate": (smu, "a"), "drain": (smu, "b")}
    result = testing.start(
        gate_drain_map, params=points_of(2001, 2000), roles=roles
    ).wait()
    assert result.state == "failed" and result.started is False
    assert result.points == [] and smu.history == []
    assert "4002000 points" in result.problems[0]["message"]["en"]


def test_the_points_are_counted_with_a_short_last_step():
    params = {**GRID, "vds_step": 0.4}
    assert "12 points" in testing.confirm(gate_drain_map, params=params)[0]["en"]


def test_the_preview_gives_the_points_and_the_time_estimate():
    params = {**GRID, "settle": 0.5, "line_settle": 1.5}
    first, second = testing.confirm(gate_drain_map, params=params)
    assert first == {"en": "15 points on 3 lines", "it": "15 punti su 3 linee"}
    # 15 * 0.5 s + 3 * 1.5 s
    assert second == {
        "en": "Estimated time: 12 s",
        "it": "Tempo stimato: 12 s",
    }


def test_the_estimate_is_written_in_hours_and_minutes_when_long():
    params = {**GRID, "settle": 100, "line_settle": 0}
    second = testing.confirm(gate_drain_map, params=params)[1]
    assert second["en"] == "Estimated time: 25 min"
    params = {**GRID, "settle": 500, "line_settle": 20}
    second = testing.confirm(gate_drain_map, params=params)[1]
    assert second["en"] == "Estimated time: 2 h 6 min"


def test_the_form_is_labelled_in_english_and_italian():
    shown = Manifest.read(Path(__file__).parent).spec("fet_sweeps:gate_drain_map")
    assert shown.name == {"en": "Gate–drain map", "it": "Mappa gate–drain"}
    assert all(p.label["it"] for p in shown.parameters)
    spec = gate_drain_map.__nanoapp__.spec
    assert [(p["x"], p["y"], p["z"], p["scale"]) for p in spec.plots if "z" in p] == [
        ("vds", "vg", "ids", "symmetric"),
        ("vds", "vg", "ig", "symmetric"),
    ]
    assert any(p.get("by") == "vg" for p in spec.plots)
    assert [c.name for c in spec.columns] == ["vg", "vds", "ids", "ig", "line", "leg"]
    assert [p.name for p in spec.parameters if p.name in spec.in_name] == [
        "vg_start",
        "vg_stop",
    ]


def test_the_map_has_four_plots_the_fourth_the_transfer_curves_of_a_family_by_drain():
    plots = gate_drain_map.__nanoapp__.spec.plots
    assert [(p["x"], p["y"], p.get("z"), p.get("by")) for p in plots] == [
        ("vds", "vg", "ids", None),
        ("vds", "vg", "ig", None),
        ("vds", "ids", None, "vg"),
        ("vg", "ids", None, "vds"),
    ]
    assert {p["leg"] for p in plots} == {"leg"}  # each draws the leg the card chooses


UP_AND_BACK = {"lines": "up_and_back"}
THERE_AND_BACK = VDS + VDS[::-1][1:]  # 0 to 1 and back to 0, the top once


def test_up_and_back_sweeps_the_drain_there_and_back_at_each_gate_with_the_gate_held():
    smu, result = run_map(**UP_AND_BACK)
    assert result.state == "done"
    assert len(result.points) == 3 * len(THERE_AND_BACK)  # both legs of every line
    for line in range(3):
        mine = result.points[line * 9 : line * 9 + 9]
        assert [p["vds"] for p in mine] == THERE_AND_BACK
        assert {p["vg"] for p in mine} == {float(line)}  # the gate stays on its level
        assert [p["leg"] for p in mine] == ["up"] * 5 + ["back"] * 4
        assert {p["line"] for p in mine} == {line}
    assert set(result.points[0]) == {"vg", "vds", "ids", "ig", "line", "leg"}
    assert result.progress == (27, 27)
    assert (
        drain_voltages(smu)[:9] == THERE_AND_BACK
    )  # and never walks back between lines


@pytest.mark.parametrize("lines", ["raster", "serpentine"])
def test_raster_and_serpentine_runs_have_no_leg(lines):
    _smu, result = run_map(lines=lines)
    assert {p["leg"] for p in result.points} == {""}


def test_the_plan_the_time_and_the_point_count_count_both_legs():
    form = {**GRID, "settle": 0.1, "line_settle": 1, **UP_AND_BACK}
    planned = testing.plan(gate_drain_map, params=form)
    assert planned["points"] == 27
    assert planned["seconds"] == pytest.approx(27 * 0.1 + 3)
    assert planned["levels"]["drain"] == THERE_AND_BACK * 3
    first, second = testing.confirm(gate_drain_map, params=form)
    assert first["en"] == "27 points on 3 lines"
    assert second["en"] == "Estimated time: 6 s"  # 2.7 s settling + 3 s of lines


def test_the_size_check_counts_both_legs():
    # 2000 gates of 1001 drain values: 2 002 000 points one way, 4 002 000 up and back
    form = {**points_of(2000, 1001), **UP_AND_BACK}
    smu = testing.SimSourceMeter(noise=0)
    roles = {"gate": (smu, "a"), "drain": (smu, "b")}
    result = testing.start(gate_drain_map, params=form, roles=roles).wait()
    assert result.state == "failed" and result.started is False
    assert "4002000 points" in result.problems[0]["message"]["en"]
    assert testing.check(gate_drain_map, params=points_of(2000, 1001)) == []


def test_lines_offers_three_choices_named_in_english_and_italian():
    spec = Manifest.read(Path(__file__).parent).spec("fet_sweeps:gate_drain_map")
    lines = next(p for p in spec.parameters if p.name == "lines")
    assert list(lines.choices) == ["raster", "serpentine", "up_and_back"]
    assert lines.choice_labels == {
        "raster": {"en": "Raster", "it": "Raster"},
        "serpentine": {"en": "Serpentine", "it": "Serpentina"},
        "up_and_back": {"en": "Up and back", "it": "Andata e ritorno"},
    }
