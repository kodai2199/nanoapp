import importlib.util
import threading
from pathlib import Path

import pytest
from nanoapp_sdk import Param, experiment, kinds, testing

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


filemeter = load("filemeter", HERE / "filemeter.py")
FileSourceMeter = load(
    "file_source_meter", HERE / "plugins" / "file-source-meter" / "file_source_meter.py"
).FileSourceMeter


@experiment(name="Sweep", columns={"vg": "V"})
def sweep(
    run,
    gate: kinds.SourceMeter,
    drain: kinds.SourceMeter,
    stop: float = Param(3.0, unit="V"),
):
    drain.set_voltage(0.5)
    for vg in run.sweep(0, stop, 1.0):
        gate.set_voltage(vg)
        run.emit(vg=vg)


def connected(directory):
    meter = FileSourceMeter()
    meter.connect(str(directory))
    return meter


def test_the_driver_is_valid():
    spec = FileSourceMeter.__nanoapp__
    assert spec.channels == ("a", "b")
    assert kinds.SourceMeter in spec.kinds


def test_voltages_are_recorded_in_order(tmp_path):
    meter = connected(tmp_path)
    for channel, volts in [("a", 1.5), ("b", 0.1), ("a", -2.0)]:
        meter.set_voltage(channel, volts)
    assert filemeter.voltages(tmp_path) == [("a", 1.5), ("b", 0.1), ("a", -2.0)]
    assert filemeter.last(tmp_path) == {"a": -2.0, "b": 0.1}


def test_a_new_instance_reads_back_the_last_voltages(tmp_path):
    first = connected(tmp_path)
    first.set_voltage("a", 1.5)
    first.set_voltage("a", 2.5)
    second = connected(tmp_path)
    assert second.measure_voltage("a") == 2.5
    assert second.measure_voltage("b") == 0.0
    assert second.measure_current("a") == pytest.approx(2.5e-6)
    assert filemeter.connects(tmp_path) == 2
    assert second.identify() == f"File source meter {tmp_path.name}"


def test_the_address_folder_is_created(tmp_path):
    connected(tmp_path / "new" / "meter")
    assert filemeter.connects(tmp_path / "new" / "meter") == 1


def test_a_method_in_fail_raises(tmp_path):
    meter = connected(tmp_path)
    filemeter.set_flags(tmp_path, fail=["set_voltage"])
    with pytest.raises(
        RuntimeError, match="file-source-meter: set_voltage told to fail"
    ):
        meter.set_voltage("a", 1.0)
    assert meter.identify()
    assert filemeter.voltages(tmp_path) == []


def test_fail_connect_from_fails_the_nth_connect_and_later(tmp_path):
    connected(tmp_path)
    filemeter.set_flags(tmp_path, fail_connect_from=2)
    with pytest.raises(RuntimeError, match="connect told to fail"):
        connected(tmp_path)
    with pytest.raises(RuntimeError, match="connect told to fail"):
        connected(tmp_path)
    assert filemeter.connects(tmp_path) == 1


def test_only_on_connect_limits_hang_and_fail_to_that_connection(tmp_path):
    first = connected(tmp_path)
    filemeter.set_flags(tmp_path, fail=["set_voltage"], only_on_connect=1)
    with pytest.raises(RuntimeError, match="told to fail"):
        first.set_voltage("a", 1.0)
    second = connected(tmp_path)  # connection 2: the flag no longer applies
    second.set_voltage("a", 1.0)
    assert filemeter.last(tmp_path)["a"] == 1.0
    with pytest.raises(RuntimeError, match="told to fail"):
        first.set_voltage("a", 2.0)  # the first connection is still told to fail


def test_only_on_connect_can_aim_at_a_later_connection(tmp_path):
    connected(tmp_path)
    filemeter.set_flags(tmp_path, fail=["set_voltage"], only_on_connect=2)
    second = connected(tmp_path)
    with pytest.raises(RuntimeError, match="told to fail"):
        second.set_voltage("a", 1.0)
    connected(tmp_path).set_voltage("a", 1.0)  # connection 3


def test_an_empty_flags_file_means_normal_behaviour(tmp_path):
    meter = connected(tmp_path)
    (tmp_path / "flags.json").write_text("")
    meter.set_voltage("a", 1.0)
    assert filemeter.last(tmp_path)["a"] == 1.0


def test_a_method_in_hang_does_not_return(tmp_path):
    meter = connected(tmp_path)
    filemeter.set_flags(tmp_path, hang=["identify"])
    thread = threading.Thread(target=meter.identify, daemon=True)
    thread.start()
    thread.join(0.3)
    assert thread.is_alive()


def test_a_sweep_ends_at_zero_in_steps_within_the_limit(tmp_path):
    meter = connected(tmp_path)
    result = testing.start(
        sweep,
        roles={"gate": (meter, "a"), "drain": (meter, "b")},
        limits={"max_step": 0.5},
    ).wait()
    assert result.state == "done"
    assert filemeter.last(tmp_path) == {"a": 0.0, "b": 0.0}
    seen = {"a": 0.0, "b": 0.0}
    for channel, volts in filemeter.voltages(tmp_path):
        assert abs(volts - seen[channel]) <= 0.5 + 1e-9
        seen[channel] = volts
