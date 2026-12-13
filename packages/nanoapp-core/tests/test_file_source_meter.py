from nanoapp_sdk import Param, experiment, kinds, testing

from core_support import filemeter
from core_support.modules import load_plugin_file
from core_support.roles import TEST_PLUGINS

FileSourceMeter = load_plugin_file(
    "file_source_meter", TEST_PLUGINS / "file-source-meter" / "file_source_meter.py"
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
    spec = FileSourceMeter.__nanoapp__.spec
    assert [channel.name for channel in spec.channels] == ["a", "b"]
    assert kinds.SourceMeter.__name__ in [kind.name for kind in spec.kinds]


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
