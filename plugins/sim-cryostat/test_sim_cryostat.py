from pathlib import Path

import pytest

from nanoapp_sdk import experiment, kinds, testing
from nanoapp_sdk.manifest import Manifest, read_table

from sim_cryostat import SimCryostat


@experiment(name="Cool", columns={"k": "K"})
def cool(run, controller: kinds.TemperatureController):
    controller.set_temperature(80.0)
    run.sleep(0.5)
    run.emit(k=controller.read_temperature())


def test_the_manifest_matches_the_code():
    testing.check_plugin()


def test_the_time_constant_is_in_the_address():
    cryostat = SimCryostat()
    cryostat.connect("SIM::0.25")
    assert cryostat.time_constant == 0.25
    cryostat.connect("SIM::0")
    assert cryostat.time_constant == 0


def test_the_cryostat_cools_to_its_set_point_in_a_run_in_seconds():
    cryostat = SimCryostat()
    cryostat.connect("SIM::0.05")
    result = testing.start(cool, roles={"controller": (cryostat, "sample")}).wait()
    assert result.state == "done"
    assert result.points[0]["k"] == pytest.approx(80.0, abs=0.1)
    assert cryostat.history == [("sample", 80.0)]


def test_the_manifest_says_the_driver_is_simulated_and_discoverable():
    assert SimCryostat.__nanoapp__.spec.simulated is True
    declared = read_table(".")["declared"]
    assert declared[0]["simulated"] is True and declared[0]["discover"] is True
    assert [k["name"] for k in declared[0]["kinds"]] == ["TemperatureController"]


def test_discover_offers_two_simulated_cryostats_without_a_connection():
    assert SimCryostat().discover() == [
        ("SIM::5", "Simulated cryostat, 5 s lag"),
        ("SIM::1", "Simulated cryostat, 1 s lag"),
    ]


@pytest.mark.parametrize("address", ["SIM::5", "SIM::0.1", "SIM::0", "SIM::30"])
def test_a_simulated_address_connects(address):
    SimCryostat().connect(address)


@pytest.mark.parametrize(
    "address", ["SIM::x", "SIM::-1", "SIM::nan", "SIM::inf", "SIM", "GPIB::5", ""]
)
def test_any_other_address_finds_nothing(address):
    with pytest.raises(ConnectionError, match=f"nothing answers at {address}"):
        SimCryostat().connect(address)


def test_the_name_is_given_in_english_and_italian():
    spec = Manifest.read(Path(__file__).parent).spec("sim_cryostat:SimCryostat")
    assert spec.name == {"en": "Simulated cryostat", "it": "Criostato simulato"}
