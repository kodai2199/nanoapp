"""Transfer curve: sweep the gate, read the drain current."""

from nanoapp_sdk import Column, Param, experiment, kinds


@experiment(
    name={"en": "Transfer curve", "it": "Curva di trasferimento"},
    columns={
        "vg": Column("V", label={"en": "Vg", "it": "Vg"}),
        "vds": Column("V", label={"en": "Vds", "it": "Vds"}),
        "ids": Column("A", label={"en": "Ids", "it": "Ids"}),
    },
    plots=[("vg", "ids")],
    in_name=("vds",),
)
def transfer_curve(
    run,
    gate: kinds.SourceMeter,
    drain: kinds.SourceMeter,
    vds: float = Param(
        0.1,
        unit="V",
        min=-1,
        max=1,
        label={"en": "Drain voltage Vds", "it": "Tensione di drain Vds"},
    ),
    vg_start: float = Param(-20, unit="V", label={"en": "Gate from", "it": "Gate da"}),
    vg_stop: float = Param(20, unit="V", label={"en": "Gate to", "it": "Gate a"}),
    step: float = Param(
        0.5,
        unit="V",
        min=0.001,
        label={"en": "Gate step", "it": "Passo del gate"},
    ),
    settle: float = Param(
        0.02,
        unit="s",
        min=0,
        label={"en": "Settling time", "it": "Tempo di assestamento"},
    ),
):
    drain.set_voltage(vds)
    for vg in run.sweep(vg_start, vg_stop, step):
        gate.set_voltage(vg)
        run.sleep(settle)
        run.emit(vg=vg, vds=vds, ids=drain.measure_current())
