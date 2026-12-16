"""F8, F15: the simulated source meter, and the dev mode's default bindings."""

import pytest

from nanoapp_sdk import Param, ParameterError, experiment, kinds, testing
from nanoapp_sdk.runtime.control import Control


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
    vg_start: float = Param(-20, unit="V"),
    vg_stop: float = Param(20, unit="V"),
    step: float = Param(0.5, unit="V", min=0.001),
    settle: float = Param(0.0, unit="s", min=0),
):
    drain.set_voltage(vds)
    for vg in run.sweep(vg_start, vg_stop, step):
        gate.set_voltage(vg)
        run.sleep(settle)
        run.emit(vg=vg, vds=vds, ids=drain.measure_current())


def test_stop_leaves_both_outputs_at_zero():
    smu = testing.SimSourceMeter()
    result = testing.start(
        transfer_curve, roles={"gate": (smu, "a"), "drain": (smu, "b")}, stop_after=5
    ).wait()
    assert result.state == "stopped"
    assert smu.voltages == {"a": 0.0, "b": 0.0, "c": 0.0}


def curve(**kwargs):
    smu = testing.SimSourceMeter(**kwargs)
    result = testing.start(
        transfer_curve,
        roles={"gate": (smu, "a"), "drain": (smu, "b")},
        params={"step": 2.0},
    ).wait()
    assert result.state == "done"
    return [point["ids"] for point in result.points]


def test_the_same_seed_gives_the_same_numbers():
    assert curve(seed=7) == curve(seed=7)
    assert curve(seed=7) != curve(seed=8)
    assert curve() == curve(seed=0)


def test_without_noise_the_curve_is_a_transistors():
    quiet = curve(noise=0)
    assert quiet == curve(noise=0, seed=99)
    assert all(later >= earlier for earlier, later in zip(quiet, quiet[1:]))
    assert quiet[-1] > 1e3 * abs(quiet[0])
    assert quiet[-1] > 0
    assert curve(seed=1) != quiet


def test_the_history_shows_that_nothing_jumped():
    smu = testing.SimSourceMeter()
    testing.start(
        transfer_curve,
        roles={"gate": (smu, "a"), "drain": (smu, "b")},
        limits={"max_step": 1.0},
        params={"step": 5.0},
    ).wait()
    gate = [volts for channel, volts in smu.history if channel == "a"]
    assert max(abs(b - a) for a, b in zip([0.0, *gate], gate)) <= 1.0 + 1e-9
    assert -20.0 in gate and 20.0 in gate and gate[-1] == 0.0


def test_it_is_a_driver_that_also_answers_raw_commands():
    spec = testing.SimSourceMeter.__nanoapp__
    assert [c.name for c in spec.spec.channels] == ["a", "b", "c"]
    assert [k.__name__ for k in spec.kinds] == ["SourceMeter", "DCMeter", "Raw"]
    smu = testing.SimSourceMeter()
    assert smu.query("*IDN?").startswith("NanoApp,SimSourceMeter")
    with pytest.raises(ValueError, match="FOO"):
        smu.query("FOO?")
    with pytest.raises(ValueError, match="BAR"):
        smu.write("BAR 1")


@experiment(name="Ask", columns={"idn": "", "i": "A"})
def ask(run, inst: kinds.Raw, out: kinds.SourceMeter):
    out.set_voltage(1.0)
    run.emit(idn=inst.query("*IDN?"), i=out.measure_current())


def test_a_role_given_and_a_role_left_out_can_be_mixed():
    smu = testing.SimSourceMeter(noise=0)
    result = testing.start(
        transfer_curve, roles={"drain": (smu, "b")}, params={"step": 10.0}
    ).wait()
    assert result.state == "done"
    assert [channel for channel, _ in smu.history] == ["b", "b"]


def test_what_the_simulator_cannot_stand_in_for_is_refused_by_name():
    @experiment(name="Three", columns={"i": "A"})
    def three(
        run, gate: kinds.SourceMeter, drain: kinds.SourceMeter, bulk: kinds.SourceMeter
    ):
        pass

    with pytest.raises(ParameterError, match="bulk") as refused:
        testing.start(three).wait()
    assert "'c'" in str(refused.value) and "--role bulk=c" in str(refused.value)

    class Thermometer(kinds.Kind):
        methods = ("read_temperature",)

    @experiment(name="Cold", columns={"t": "K"})
    def cold(run, stage: Thermometer):
        pass

    with pytest.raises(ParameterError, match="stage"):
        testing.start(cold).wait()


# --- channel c: a diode ----------------------------------------------------------------


def diode(volts, **kwargs):
    smu = testing.SimSourceMeter(**{"noise": 0, **kwargs})
    smu.set_voltage("c", volts)
    return smu.measure_current("c")


def test_the_diode_turns_on_steeply_and_then_bends_to_a_resistor():
    assert 1e-8 < diode(0.4) < 1e-7
    assert 1e-6 < diode(0.5) < 1e-5
    assert 5e-5 < diode(0.6) < 2e-4  # a hundred microamperes near 0.6 V
    assert 5e-4 < diode(0.7) < 2e-3  # a milliampere near 0.7 V
    assert 2e-3 < diode(0.8) < 5e-3
    # each 0.1 V multiplies the current until the series resistance takes over
    assert diode(0.5) / diode(0.4) > 30
    assert diode(0.6) / diode(0.5) > 20
    assert diode(0.8) / diode(0.7) < 3
    # high up the curve is a straight line: slope 1 / RS, whatever the voltage
    rs = testing.SimSourceMeter.RS
    slope = (diode(10.0) - diode(9.0)) / 1.0
    assert slope == pytest.approx(1 / rs, rel=1e-2)
    assert diode(10.0) == pytest.approx((10.0 - 0.8) / rs, rel=0.1)


def test_the_diode_survives_a_huge_voltage():
    assert diode(1e4) == pytest.approx(1e4 / testing.SimSourceMeter.RS, rel=0.01)
    assert diode(-1e4) == pytest.approx(-testing.SimSourceMeter.IS, rel=1e-3)


def test_a_wrong_channel_names_the_three_that_exist():
    smu = testing.SimSourceMeter()
    with pytest.raises(ValueError, match="a, b, c") as raised:
        smu.set_voltage("d", 1.0)
    assert "'d'" in str(raised.value)
    with pytest.raises(ValueError, match="a, b, c"):
        smu.measure_current("x")


class DCMeter(kinds.Kind):
    """An experiment's own copy of the Keithley plugin's kind: same name and methods."""

    methods = ("start_meter", "meter_voltage", "meter_current", "end_meter")
    safe = "end_meter"
    at_end = ("zero",)


def test_sim_source_meter_plays_meter():
    def read(mode, smu):
        @experiment(name="Meter", columns={"v": "V", "i": "A"})
        def measure(run, meter: DCMeter):
            meter.start_meter(mode, 0.01)
            assert smu.meters == {"c": mode}
            run.emit(v=meter.meter_voltage(), i=meter.meter_current())

        result = testing.start(measure, roles={"meter": (smu, "c")}).wait()
        assert result.state == "done", result.error
        assert smu.meters == {}  # the run's end called end_meter
        return result.points[0]

    smu = testing.SimSourceMeter(noise=0)
    smu.voltages["c"] = 0.3  # what a voltmeter finds across the terminals
    assert read("voltmeter", smu) == {"v": 0.3, "i": 0.0}
    smu.voltages["c"] = 0.0
    assert read("ammeter", smu) == {"v": 0.0, "i": 0.0}
    smu.voltages["c"] = 0.8
    point = read("as_is", smu)
    assert point["v"] == 0.8 and point["i"] > 0
    assert smu.voltages["c"] == 0.8  # as it is: nothing changed


def test_sim_source_meter_walks_under_the_channels_steps(monkeypatch):
    smu = testing.SimSourceMeter(noise=0)
    smu.voltages["a"] = 0.5
    waits = []
    monkeypatch.setattr(Control, "sleep", lambda self, seconds: waits.append(seconds))

    @experiment(name="Meter", columns={"v": "V"})
    def measure(run, meter: DCMeter):
        meter.start_meter("ammeter", 0.01)
        assert waits == [0.05] * 4  # five steps from 0.5 V to 0, none before the first
        smu.voltages["a"] = 0.3  # a level the run left on the output
        smu.history.clear()
        waits.clear()
        run.emit(v=meter.meter_voltage())

    result = testing.start(
        measure,
        roles={"meter": (smu, "a")},
        limits={"max_step": 0.1, "step_delay": 0.05},
    ).wait()
    assert result.state == "done", result.error
    assert [volts for _, volts in smu.history] == pytest.approx([0.2, 0.1, 0.0])
    assert waits == [0.05, 0.05]  # end_meter walked the same way
