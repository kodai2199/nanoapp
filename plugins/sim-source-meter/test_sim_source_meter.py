from pathlib import Path

import pytest
from nanoapp_sdk import Param, experiment, kinds, testing
from nanoapp_sdk.manifest import Manifest, read_table
from sim_source_meter import SimSourceMeter


@experiment(name="Sweep", columns={"vg": "V", "ids": "A"})
def sweep(
    run,
    gate: kinds.SourceMeter,
    drain: kinds.SourceMeter,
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


def test_every_session_gives_the_same_numbers():
    first, second = SimSourceMeter(), SimSourceMeter()
    first.connect("SIM::1")
    second.connect("SIM::1")
    assert readings(first) == readings(second)


def test_a_sweep_runs_with_the_driver_on_both_roles():
    meter = SimSourceMeter()
    meter.connect("SIM::1")
    result = testing.start(
        sweep, roles={"gate": (meter, "a"), "drain": (meter, "b")}
    ).wait()
    assert result.state == "done"
    assert len(result.points) == 11
    assert meter.voltages == {"a": 0.0, "b": 0.0, "c": 0.0}


def test_the_manifest_says_the_driver_is_simulated():
    assert SimSourceMeter.__nanoapp__.spec.simulated is True
    declared = read_table(".")["declared"]
    assert declared[0]["simulated"] is True and declared[0]["discover"] is True


def test_discover_offers_one_simulated_meter_without_a_connection():
    assert SimSourceMeter().discover() == [("SIM::1", "Simulated source meter")]


def test_the_one_simulated_address_connects():
    SimSourceMeter().connect("SIM::1")


@pytest.mark.parametrize(
    "address", ["SIM::2", "SIM::4", "SIM::9", "SIM::0", "SIM::x", "SIM", "GPIB::5", ""]
)
def test_any_other_address_finds_nothing(address):
    meter = SimSourceMeter()
    with pytest.raises(ConnectionError, match=f"nothing answers at {address}"):
        meter.connect(address)


def test_the_name_is_given_in_english_and_italian():
    # the Italian name is in strings.toml; the manifest carries both languages
    spec = Manifest.read(Path(__file__).parent).spec("sim_source_meter:SimSourceMeter")
    assert spec.name == {"en": "Simulated source meter", "it": "Source meter simulato"}


@experiment(name="Edge", columns={"v": "V"})
def edge(run, out: kinds.SourceMeter):
    out.check_level(1.0)
    out.jump(1.0)
    run.emit(v=out.measure_voltage())


def test_the_simulator_jumps_in_one_command_and_checks_levels_by_default():
    meter = SimSourceMeter(noise=0)
    limits = {"max_edge": 1.0, "max_step": 0.1, "max_voltage": 5.0}
    result = testing.start(edge, roles={"out": (meter, "a")}, limits=limits).wait()
    assert result.state == "done", result.error
    assert meter.history[0] == ("a", 1.0)  # one command, no steps of 0.1 V
