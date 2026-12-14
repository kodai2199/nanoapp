from pathlib import Path

import pytest

import temperature
from nanoapp_sdk import testing
from nanoapp_sdk.manifest import Manifest
from temperature import settle_timeout, set_temperature


class Clock:
    """A made-up clock: each reading of it is one more sample, ``step`` seconds later."""

    def __init__(self, step=1.0):
        self.now, self.step = 0.0, step

    def __call__(self):
        self.now += self.step
        return self.now


class Scripted(testing.SimCryostat):
    """A cryostat that reads what the script says, the last value for ever.

    Setting the temperature reads it back first, so the script starts with that."""

    def __init__(self, script):
        super().__init__()
        self.script = [300.0, *script]

    def read_temperature(self, channel):
        return self.script.pop(0) if len(self.script) > 1 else self.script[0]


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(temperature, "INTERVAL", 0.001)


def made_up_clock(monkeypatch, step=1.0):
    monkeypatch.setattr(temperature, "monotonic", Clock(step))


def run(cryostat, **params):
    params = {"target": 80.0, "dwell": 3.0, "timeout": 100.0} | params
    return testing.start(
        set_temperature, roles={"controller": (cryostat, "sample")}, params=params
    ).wait()


def test_the_manifest_matches_the_code():
    testing.check_plugin()


def test_the_declaration_is_what_the_spec_says():
    spec = Manifest.read(Path(__file__).parent).spec("temperature:set_temperature")
    assert spec.name == {"en": "Set temperature", "it": "Imposta la temperatura"}
    assert [(r.name, r.kind) for r in spec.roles] == [
        ("controller", "TemperatureController")
    ]
    assert {p.name: p.default for p in spec.parameters} == {
        "target": 300.0,
        "tolerance": 0.1,
        "dwell": 60.0,
        "timeout": 1800.0,
    }
    assert [(c.name, c.unit) for c in spec.columns] == [
        ("t", "s"),
        ("temperature", "K"),
    ]
    assert spec.plots == (["t", "temperature"],)
    assert spec.in_name == ("target",)


def test_it_ends_done_once_the_temperature_has_stayed_within_tolerance_for_the_dwell():
    cryostat = testing.SimCryostat(noise=0.01, time_constant=0.02)
    result = run(cryostat, target=80.0, tolerance=0.5, dwell=0.05, timeout=5.0)
    assert result.state == "done"
    assert cryostat.history == [("sample", 80.0)]  # set once, then only read
    assert set(result.points[0]) == {"t", "temperature"}
    assert abs(result.points[-1]["temperature"] - 80.0) <= 0.5
    assert result.points[-1]["t"] >= 0.05


def test_the_dwell_counts_from_the_first_reading_that_stays_within_tolerance(
    monkeypatch,
):
    made_up_clock(monkeypatch)
    cryostat = Scripted([80.0, 80.0, 79.0] + [80.05] * 20)  # in, in, out, in for good
    result = run(cryostat, dwell=3.0)
    assert result.state == "done"
    assert [p["temperature"] for p in result.points][:4] == [80.0, 80.0, 79.0, 80.05]
    assert [p["t"] for p in result.points][-1] == 7.0  # in at 4 s, 3 s later


def test_a_dwell_of_zero_ends_at_the_first_reading_within_tolerance(monkeypatch):
    made_up_clock(monkeypatch)
    result = run(Scripted([79.0, 80.0]), dwell=0.0)
    assert result.state == "done" and len(result.points) == 2


def test_a_temperature_that_never_settles_fails_with_its_sentence_at_the_timeout(
    monkeypatch,
):
    made_up_clock(monkeypatch, step=600.0)
    result = run(Scripted([79.2]), timeout=1800.0)
    assert result.state == "failed"
    assert result.error.message == "79.2 K, not within 0.1 K of 80 K after 30 min"
    assert result.error.it == "79,2 K, non entro 0,1 K da 80 K dopo 30 min"
    assert result.points[-1]["t"] == 1800.0  # it was recorded to the end


def test_a_short_timeout_is_said_in_seconds(monkeypatch):
    made_up_clock(monkeypatch)
    result = run(Scripted([79.2]), timeout=10.0)
    assert result.error.message == "79.2 K, not within 0.1 K of 80 K after 10 s"


def test_the_sentence_is_given_in_italian_too():
    error = settle_timeout(79.2, 80.0, 0.1, 1800.0)
    assert str(error) == "79.2 K, not within 0.1 K of 80 K after 30 min"
    assert error.it == "79,2 K, non entro 0,1 K da 80 K dopo 30 min"


def test_a_target_above_max_temperature_fails_before_the_cryostat_is_touched():
    cryostat = testing.SimCryostat()
    result = testing.start(
        set_temperature,
        roles={"controller": (cryostat, "sample")},
        params={"target": 500.0},
        limits={"max_temperature": 400.0},
    ).wait()
    assert (result.state, result.error.type) == ("failed", "LimitError")
    assert cryostat.history == []


def test_the_time_column_is_called_time_not_t():
    spec = Manifest.read(Path(__file__).parent).spec("temperature:set_temperature")
    labels = {column.name: column.label for column in spec.columns}
    assert labels["t"] == {"en": "Time", "it": "Tempo"}
