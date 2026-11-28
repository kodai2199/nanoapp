from nanoapp_sdk import Param, experiment, roles, testing
from sim_source_meter import SimSourceMeter


@experiment(name="Sweep", columns={"vg": "V", "ids": "A"})
def sweep(
    run,
    gate: roles.SourceMeter,
    drain: roles.SourceMeter,
    step: float = Param(1.0, unit="V", min=0.001),
):
    drain.set_voltage(0.1)
    for vg in run.sweep(-5, 5, step):
        gate.set_voltage(vg)
        run.emit(vg=vg, ids=drain.measure_current())


def readings(meter):
    meter.set_voltage("a", 5.0)
    meter.set_voltage("b", 0.1)
    return [meter.measure_current("b") for _ in range(5)]


def test_the_manifest_matches_the_code():
    testing.check_plugin()


def test_the_same_address_gives_the_same_numbers():
    first, second = SimSourceMeter(), SimSourceMeter()
    first.connect("SIM::7")
    second.connect("SIM::7")
    assert readings(first) == readings(second)


def test_the_address_number_is_the_seed():
    meter = SimSourceMeter()
    meter.connect("SIM::7")
    assert readings(meter) == readings(testing.SimSourceMeter(seed=7))


def test_an_address_without_a_number_uses_seed_zero():
    meter = SimSourceMeter()
    meter.connect("SIM")
    assert readings(meter) == readings(testing.SimSourceMeter(seed=0))


def test_a_sweep_runs_with_the_driver_on_both_roles():
    meter = SimSourceMeter()
    meter.connect("SIM::1")
    result = testing.run(sweep, roles={"gate": (meter, "a"), "drain": (meter, "b")})
    assert result.state == "done"
    assert len(result.points) == 11
    assert meter.voltages == {"a": 0.0, "b": 0.0}
