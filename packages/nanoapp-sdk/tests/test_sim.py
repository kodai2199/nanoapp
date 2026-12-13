"""F8, F15: the simulated source meter, and the dev mode's default bindings."""

import pytest

from nanoapp_sdk import Param, ParameterError, experiment, kinds, testing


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


def test_the_sweep_covers_the_range():
    result = testing.start(transfer_curve, params={"step": 1.0}).wait()
    assert result.state == "done"
    assert len(result.points) == 41
    assert result.points[0]["vg"] == -20.0
    assert result.points[-1]["vg"] == 20.0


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


def test_it_starts_at_zero_and_remembers_every_voltage_it_was_asked_for():
    smu = testing.SimSourceMeter()
    assert smu.voltages == {"a": 0.0, "b": 0.0, "c": 0.0}
    assert smu.history == []
    smu.set_voltage("a", 1.5)
    smu.set_voltage("b", 0.1)
    assert smu.voltages == {"a": 1.5, "b": 0.1, "c": 0.0}
    assert smu.history == [("a", 1.5), ("b", 0.1)]
    assert smu.measure_voltage("a") == 1.5
    assert isinstance(smu.measure_current("b"), float)
    assert abs(smu.measure_current("a")) < 1e-6  # the gate only leaks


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
    assert spec.kinds == (kinds.SourceMeter, kinds.Raw)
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


def test_kinds_left_out_are_bound_to_one_simulated_source_meter():
    result = testing.start(ask).wait()
    assert result.state == "done"
    assert result.points[0]["idn"].startswith("NanoApp,SimSourceMeter")
    assert result.log == ["raw query: *IDN?"]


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


def test_the_diode_conducts_one_way_and_never_goes_down():
    volts = [-5 + 0.05 * n for n in range(161)]  # -5 V to 3 V
    amps = [diode(v) for v in volts]
    assert all(later >= earlier for earlier, later in zip(amps, amps[1:]))
    assert amps[0] < 0 < amps[-1]


def test_the_diode_in_reverse_gives_about_minus_its_saturation_current():
    for volts in (-0.5, -1.0, -5.0):
        assert diode(volts) == pytest.approx(-testing.SimSourceMeter.IS, rel=1e-3)
    assert diode(0.0) == 0.0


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


def test_the_diode_is_deterministic_and_has_the_same_noise_as_the_others():
    assert diode(0.9) == diode(0.9, seed=3)
    assert diode(-1.0, noise=1e-9) == diode(-1.0, noise=1e-9)
    noisy = [diode(-1.0, noise=1e-9, seed=seed) for seed in range(30)]
    assert len(set(noisy)) == 30
    assert max(abs(i) for i in noisy) < 1e-7  # nanoamperes, not more


def test_the_diode_does_not_depend_on_the_other_channels():
    smu = testing.SimSourceMeter(noise=0)
    alone = diode(0.9)
    smu.set_voltage("a", 20.0)
    smu.set_voltage("b", 0.5)
    smu.set_voltage("c", 0.9)
    assert smu.measure_current("c") == alone
    assert smu.measure_current("b") > 1e-6  # the transistor is unchanged
    smu.set_voltage("c", 1.0)
    assert smu.voltages == {"a": 20.0, "b": 0.5, "c": 1.0}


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


def test_the_defaults_give_channels_a_and_b_only_and_c_only_when_asked():
    @experiment(name="Three", columns={"i": "A"})
    def three(
        run, one: kinds.SourceMeter, two: kinds.SourceMeter, six: kinds.SourceMeter
    ):
        pass

    spec = three.__nanoapp__
    with pytest.raises(ParameterError, match="six"):
        testing._with_defaults(spec, None)
    sim = testing.SimSourceMeter()
    roles = testing._with_defaults(spec, {"six": (sim, "c")})
    assert roles["six"] == (sim, "c")
    assert (roles["one"][1], roles["two"][1]) == ("a", "b")
    assert roles["one"][0] is roles["two"][0] and roles["one"][0] is not sim
