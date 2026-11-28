"""Transfer curve: sweep the gate, read the drain current."""

from nanoapp_sdk import Param, experiment, roles


@experiment(
    name="Transfer curve",
    columns={"vg": "V", "vds": "V", "ids": "A"},
    plots=[("vg", "ids")],
    in_name=("vds",),
)
def transfer_curve(
    run,
    gate: roles.SourceMeter,
    drain: roles.SourceMeter,
    vds: float = Param(0.1, unit="V", min=-1, max=1),
    vg_start: float = Param(-20, unit="V"),
    vg_stop: float = Param(20, unit="V"),
    step: float = Param(0.5, unit="V", min=0.001),
    settle: float = Param(0.02, unit="s", min=0),
):
    drain.set_voltage(vds)
    for vg in run.sweep(vg_start, vg_stop, step):
        gate.set_voltage(vg)
        run.sleep(settle)
        run.emit(vg=vg, vds=vds, ids=drain.measure_current())
