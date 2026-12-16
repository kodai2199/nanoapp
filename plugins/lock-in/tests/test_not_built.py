"""Until G2 builds the run, measure says so."""

from nanoapp_sdk import driver, testing

from lock_in.form import LockinMeasurement
from lock_in.kinds import DCSource


@driver(name="Bench", channels=("aux1",))
class Bench(DCSource):
    def connect(self, address):
        pass

    def set_level(self, channel, v):
        pass

    def level(self, channel):
        return 0.0


def test_measure_is_not_built_yet():
    roles = {"aux": [(Bench(), "aux1", {"use": "fixed"})]}
    result = testing.start(LockinMeasurement, roles=roles).wait()
    assert result.state == "failed" and "not built yet" in result.error.message
