"""Test experiment written for SDK 0.5: a gate sweep on a source meter, as the old SDK saw it."""

from nanoapp_sdk import Param, experiment, kinds


@experiment(
    name="Old sweep",
    columns={"vg": "V", "i": "A"},
    plots=[("vg", "i")],
)
def old_sweep(
    run,
    gate: kinds.SourceMeter,
    start: float = Param(0.0, unit="V"),
    stop: float = Param(2.0, unit="V"),
    step: float = Param(0.5, unit="V", min=0.001),
):
    for vg in run.sweep(start, stop, step):
        gate.set_voltage(vg)
        run.emit(vg=vg, i=gate.measure_current())
