"""P8, P15: the kinds copy the drivers' by name, exactly."""

from pathlib import Path

import pytest
from nanoapp_sdk import kinds as sdk_kinds
from nanoapp_sdk.manifest import read_table

from lock_in import kinds

PLUGINS = Path(__file__).resolve().parents[2]
DRIVERS = {"sr830": None, "hp34401a": ["Multimeter"], "keithley": ["DCMeter"]}


def declared(plugin, name):
    for block in read_table(PLUGINS / plugin)["declared"]:
        for kind in block.get("kinds", []):
            if kind["name"] == name:
                return kind
    return None


@pytest.mark.parametrize(
    "kind", [kinds.LockIn, kinds.SineOutput, kinds.DCSource, kinds.Voltmeter]
)
def test_the_sr830_kinds_are_copied_exactly(kind):
    assert kind.describe() == declared("sr830", kind.__name__)


def test_the_multimeter_and_the_dc_meter_are_copied_exactly():
    assert kinds.Multimeter.describe() == declared("hp34401a", "Multimeter")
    assert kinds.DCMeter.describe() == declared("keithley", "DCMeter")


def test_the_lock_in_carries_the_frequency():
    assert {"set_frequency", "frequency"} <= set(kinds.LockIn.methods)
    assert kinds.LockIn.limits == ("max_frequency",)


def test_the_source_meter_is_the_sdks():
    assert kinds.SourceMeter is sdk_kinds.SourceMeter
