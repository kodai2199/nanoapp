"""The columns and plots the form gives the run (R8, R9)."""

from nanoapp_sdk import Map, Plot, testing

from lock_in.form import LockinMeasurement
from rig import Meter, Rig, aux, inner, lockin, outer, sine


def layout(roles, params=None):
    return testing.layout(LockinMeasurement, params=params, roles=roles)


def inner_aux(rig, **more):
    return {
        "lockin": lockin(rig, name="li"),
        "aux": [aux(rig, 1, **inner(0.0, 1.0, 3))],
    }


def named(y, x):
    return {"en": f"{y} against {x}", "it": f"{y} in funzione di {x}"}


def test_layout_per_sequence():
    rig = Rig()
    single = layout({"lockin": lockin(rig, name="li"), "aux": [aux(rig, 1, value=0.5)]})
    assert (
        single.plots == ()
    )  # a single point has no plot: its values go on the readings line
    sweep = layout(inner_aux(rig), {"sequence": "sweep"})
    assert sweep.plots == (
        Plot("aux1", ("li_X", "li_Y"), title=named("li_X, li_Y", "aux1")),
        Plot("aux1", "li_R", title=named("li_R", "aux1")),
        Plot("aux1", "li_phase", title=named("li_phase", "aux1")),
    )
    roles = inner_aux(rig)
    roles["aux"].append(aux(rig, 2, **outer(0.0, 1.0, 2)))
    roles["aux_in"] = [(rig, "in1", {"name": "bias"})]
    maps = layout(roles, {"sequence": "map"}).plots
    assert maps == (
        Map("aux1", "aux2", "li_R", xs=(0.0, 0.5, 1.0), ys=(0.0, 1.0)),
        Map(
            "aux1", "aux2", "li_X", xs=(0.0, 0.5, 1.0), ys=(0.0, 1.0), scale="symmetric"
        ),
        Map("aux1", "aux2", "li_phase", xs=(0.0, 0.5, 1.0), ys=(0.0, 1.0)),
        Map("aux1", "aux2", "bias", xs=(0.0, 0.5, 1.0), ys=(0.0, 1.0)),
    )


def test_a_sweep_has_one_plot_per_other_reading_and_the_converted_value_is_the_one():
    rig = Rig()
    roles = inner_aux(rig)
    roles["aux_in"] = [(rig, "in1", {"name": "bias", "conversion": "voltage"})]
    plots = layout(roles, {"sequence": "sweep"}).plots
    assert [p.y for p in plots if str(p.y).startswith("bias")] == ["bias"]


def test_a_downward_axis_is_drawn_on_an_increasing_one():
    rig = Rig()
    roles = {"lockin": lockin(rig), "aux": [aux(rig, 1, **inner(1.0, 0.0, 3))]}
    plot = layout(roles, {"sequence": "sweep"}).plots[0]
    assert plot.x == "aux1"
    roles["aux"].append(aux(rig, 2, **outer(2.0, 1.0, 2)))
    maps = layout(roles, {"sequence": "map"}).plots
    assert maps[0].xs == (0.0, 0.5, 1.0) and maps[0].ys == (1.0, 2.0)


def test_the_frequency_is_an_axis_like_the_others():
    rig = Rig()
    params = {"sequence": "sweep", "frequency_use": "inner", "freq_points": 3}
    plots = layout({"lockin": lockin(rig, name="li")}, params).plots
    assert plots[1] == Plot("frequency", "li_R", title=named("li_R", "frequency"))


def test_columns_and_units():
    rig, meter = Rig(), Meter()
    roles = {
        "lockin": lockin(rig, name="li", quantities=["X", "phase"]),
        "sine": sine(rig, value=0.1, ratio=0.5),
        "aux": [aux(rig, 1, value=0.0)],
        "keithley_sources": [
            (meter, "a", {"v_name": "vg", "i_name": "ig", "conversion": "sr570"})
        ],
        "multimeters": [(rig, "in", {"name": "dmm"})],
    }
    columns = layout(roles).columns
    assert list(columns) == [
        "frequency", "detection_frequency",
        "sine", "sine_read", "sine_sample", "aux1", "aux1_read",
        "a", "a_read", "li_X", "li_phase", "dmm", "vg", "vg_raw", "ig",
    ]  # fmt: skip
    units = {
        "frequency": "Hz",
        "sine": "V",
        "li_X": "V",
        "li_phase": "deg",
        "vg": "A",
        "vg_raw": "V",
        "ig": "A",
    }
    assert all(columns[name] == unit for name, unit in units.items())


def test_a_current_input_makes_amperes():
    rig = Rig()
    columns = layout({"lockin": lockin(rig, name="li")}, {"input": "I 1M"}).columns
    assert columns["li_R"] == "A" and columns["li_phase"] == "deg"
