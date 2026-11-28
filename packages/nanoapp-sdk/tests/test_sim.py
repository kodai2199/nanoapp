"""F8, F15: the simulated source meter, and the dev mode's default bindings."""

import pytest

from nanoapp_sdk import Param, ParameterError, experiment, roles, testing


@experiment(
    name="Transfer curve",
    columns={"vg": "V", "vds": "V", "ids": "A"},
    plots=[("vg", "ids")],
)
def transfer_curve(
    run,
    gate: roles.SourceMeter,
    drain: roles.SourceMeter,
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
    result = testing.run(transfer_curve, params={"step": 1.0})
    assert result.state == "done"
    assert len(result.points) == 41
    assert result.points[0]["vg"] == -20.0
    assert result.points[-1]["vg"] == 20.0


def test_stop_leaves_both_outputs_at_zero():
    smu = testing.SimSourceMeter()
    result = testing.run(
        transfer_curve, roles={"gate": (smu, "a"), "drain": (smu, "b")}, stop_after=5
    )
    assert result.state == "aborted"
    assert smu.voltages == {"a": 0.0, "b": 0.0}


def curve(**kwargs):
    smu = testing.SimSourceMeter(**kwargs)
    result = testing.run(
        transfer_curve,
        roles={"gate": (smu, "a"), "drain": (smu, "b")},
        params={"step": 2.0},
    )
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
    assert smu.voltages == {"a": 0.0, "b": 0.0}
    assert smu.history == []
    smu.set_voltage("a", 1.5)
    smu.set_voltage("b", 0.1)
    assert smu.voltages == {"a": 1.5, "b": 0.1}
    assert smu.history == [("a", 1.5), ("b", 0.1)]
    assert smu.measure_voltage("a") == 1.5
    assert isinstance(smu.measure_current("b"), float)
    assert abs(smu.measure_current("a")) < 1e-6  # the gate only leaks


def test_the_history_shows_that_nothing_jumped():
    smu = testing.SimSourceMeter()
    testing.run(
        transfer_curve,
        roles={"gate": (smu, "a"), "drain": (smu, "b")},
        limits={"max_step": 1.0},
        params={"step": 5.0},
    )
    gate = [volts for channel, volts in smu.history if channel == "a"]
    assert max(abs(b - a) for a, b in zip([0.0, *gate], gate)) <= 1.0 + 1e-9
    assert -20.0 in gate and 20.0 in gate and gate[-1] == 0.0


def test_it_is_a_driver_that_also_answers_raw_commands():
    spec = testing.SimSourceMeter.__nanoapp__
    assert spec.channels == ("a", "b")
    assert spec.roles == (roles.SourceMeter, roles.Raw)
    smu = testing.SimSourceMeter()
    assert smu.query("*IDN?").startswith("NanoApp,SimSourceMeter")
    with pytest.raises(ValueError, match="FOO"):
        smu.query("FOO?")
    with pytest.raises(ValueError, match="BAR"):
        smu.write("BAR 1")


@experiment(name="Ask", columns={"idn": "", "i": "A"})
def ask(run, inst: roles.Raw, out: roles.SourceMeter):
    out.set_voltage(1.0)
    run.emit(idn=inst.query("*IDN?"), i=out.measure_current())


def test_roles_left_out_are_bound_to_one_simulated_source_meter():
    result = testing.run(ask)
    assert result.state == "done"
    assert result.points[0]["idn"].startswith("NanoApp,SimSourceMeter")
    assert result.log == ["raw query: *IDN?"]


def test_a_role_given_and_a_role_left_out_can_be_mixed():
    smu = testing.SimSourceMeter(noise=0)
    result = testing.run(
        transfer_curve, roles={"drain": (smu, "b")}, params={"step": 10.0}
    )
    assert result.state == "done"
    assert [channel for channel, _ in smu.history] == ["b", "b"]


def test_what_the_simulator_cannot_stand_in_for_is_refused_by_name():
    @experiment(name="Three", columns={"i": "A"})
    def three(
        run, gate: roles.SourceMeter, drain: roles.SourceMeter, bulk: roles.SourceMeter
    ):
        pass

    with pytest.raises(ParameterError, match="bulk"):
        testing.run(three)

    class Thermometer(roles.Role):
        methods = ("read_temperature",)

    @experiment(name="Cold", columns={"t": "K"})
    def cold(run, stage: Thermometer):
        pass

    with pytest.raises(ParameterError, match="stage"):
        testing.run(cold)
