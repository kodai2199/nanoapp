"""The drawing beside "Direction" (M9.1 B2, A13): the way the sweep goes, declared on the heading
through the SDK like any plugin's, so the app has no rule of its own for it."""

import pytest
from nanoapp_sdk.declare.drawing import run_drawings
from nanoapp_sdk.declare.form import build_form

from fet_core import legs
from fet_sweeps import gate_drain_map, output_curve, transfer_curve


PICKS = {
    "gate": {"channel": "sim:a", "kind": "SourceMeter"},
    "drain": {"channel": "sim:b", "kind": "SourceMeter"},
}


def drawn(experiment, **values):
    decl = experiment.__nanoapp__
    return run_drawings(decl, build_form(decl, values, PICKS), "fet-sweeps:test")


def levels(shown):
    return [path["levels"] for path in shown["Direction"]]


@pytest.mark.parametrize(
    "params",
    [
        {"vg_start": 0, "vg_stop": 1, "step": 0.5},
        {"vg_start": 0, "vg_stop": 1, "step": 0.5, "sweep_back": True},
        {"vg_start": 0, "vg_stop": 1, "step": 0.5, "sweep_back": True, "cycles": 3},
    ],
)
def test_the_transfer_drawing_is_the_sweep_the_run_walks(params):
    back, cycles = params.get("sweep_back", False), params.get("cycles", 1)
    want = legs(0, 1, 0.5, back, cycles)
    assert levels(drawn(transfer_curve, **params)) == [want]
    assert [p["dashed"] for p in drawn(transfer_curve, **params)["Direction"]] == [
        False
    ]


def test_the_output_drawing_is_the_drain_sweep_once():
    shown = drawn(
        output_curve,
        vds_start=0,
        vds_stop=1,
        vds_step=0.5,
        gate_voltages="0, 5, 10",
        sweep_back=True,
    )
    assert levels(shown) == [legs(0, 1, 0.5, True, 1)]
    assert list(shown) == [
        "Direction"
    ]  # beside no other heading, and not beside the loose fields


def test_a_long_sweep_is_drawn_thinned_to_the_most_a_drawing_takes():
    shown = drawn(transfer_curve, vg_start=-20, vg_stop=20, step=0.001)
    (path,) = levels(shown)
    assert 100 < len(path) <= 10_000
    assert path[0] == -20 and path[-1] == 20


def test_a_sweep_too_large_to_plan_has_no_drawing():
    assert drawn(transfer_curve, vg_start=-1e5, vg_stop=1e5, step=0.001) == {}


MAP = {
    "vg_start": 0,
    "vg_stop": 4,
    "vg_step": 1,
    "vds_start": 0,
    "vds_stop": 1,
    "vds_step": 0.5,
}


@pytest.mark.parametrize("lines", ["raster", "serpentine", "up_and_back"])
def test_the_map_draws_the_drain_over_its_first_three_gate_lines(lines):
    """Raster: up, walk back, up. Serpentine: up, down, up. Up and back: up, down at each line."""
    shown = drawn(gate_drain_map, lines=lines, **MAP)
    assert list(shown) == ["Lines"]  # beside Lines, and nowhere else
    (path,) = shown["Lines"]
    up, down = [0.0, 0.5, 1.0], [1.0, 0.5, 0.0]
    if lines == "raster":
        want = up + [0.0] + up + [0.0] + up
    elif lines == "serpentine":
        want = up + down + up
    else:
        want = (up + down[1:]) * 3
    assert path["levels"] == want
    assert path["dashed"] is False


def test_a_map_too_large_to_plan_has_no_drawing():
    big = {**MAP, "vg_step": 0.001, "vds_step": 0.0001}
    assert drawn(gate_drain_map, **big) == {}


def test_the_manifest_says_where_the_drawing_goes():
    for experiment in (transfer_curve, output_curve):
        spec = experiment.__nanoapp__.spec
        assert {p.name for p in spec.parameters if p.drawing} == {
            "sweep_back",
            "cycles",
        }
        assert spec.drawing is False  # beside a heading, not beside the loose fields
    spec = gate_drain_map.__nanoapp__.spec  # beside Lines
    assert {p.name for p in spec.parameters if p.drawing} == {"lines"}
