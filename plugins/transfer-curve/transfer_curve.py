"""Transfer curve: sweep the gate (up, and optionally back), read the drain and gate currents."""

from nanoapp_sdk import Column, Param, Plot, experiment, kinds


@experiment(
    name={"en": "Transfer curve", "it": "Curva di trasferimento"},
    columns={
        "vg": Column("V", label={"en": "Vg", "it": "Vg"}),
        "vds": Column("V", label={"en": "Vds", "it": "Vds"}),
        "ids": Column("A", label={"en": "Ids", "it": "Ids"}),
        "ig": Column("A", label={"en": "Ig", "it": "Ig"}),
    },
    plots=[
        Plot("vg", "ids", directions=True),
        Plot("vg", "ids", log_y=True, directions=True),
        Plot("vg", "ig", directions=True),
    ],
    in_name=("vds",),
    analyses=("Threshold voltage", "Transconductance and mobility", "Gate leakage"),
)
def transfer_curve(
    run,
    gate: kinds.SourceMeter,
    drain: kinds.SourceMeter,
    vds: float = Param(
        0.1,
        unit="V",
        min=-40,
        max=40,
        label={"en": "Drain voltage Vds", "it": "Tensione di drain Vds"},
    ),
    vg_start: float = Param(-20, unit="V", label={"en": "Gate from", "it": "Gate da"}),
    vg_stop: float = Param(20, unit="V", label={"en": "Gate to", "it": "Gate a"}),
    step: float = Param(
        0.1,  # fine enough for the subthreshold swing: about ten points per volt
        unit="V",
        min=0.001,
        label={"en": "Gate step", "it": "Passo del gate"},
    ),
    sweep_back: bool = Param(
        False,
        label={"en": "Sweep back", "it": "Ritorno"},
        help={
            "en": "After the gate reaches its end, sweep it back to where it started.",
            "it": "Dopo l'arrivo del gate, lo riporta al punto di partenza.",
        },
    ),
    cycles: int = Param(
        1,
        min=1,
        max=50,
        label={"en": "Cycles", "it": "Cicli"},
        help={
            "en": "How many times the gate goes there and back.",
            "it": "Quante volte il gate va e torna.",
        },
        when=("sweep_back", True),
    ),
    settle: float = Param(
        0.02,
        unit="s",
        min=0,
        label={"en": "Settling time", "it": "Tempo di assestamento"},
    ),
):
    # A leg starts where the one before ended: its first point would repeat that one, so it is
    # skipped, and every leg is monotonic.
    legs = [(vg_start, vg_stop)]
    if sweep_back:
        legs = [(vg_start, vg_stop), (vg_stop, vg_start)] * (cycles or 1)
    drain.set_voltage(vds)
    for number, (first, last) in enumerate(legs):
        for index, vg in enumerate(run.sweep(first, last, step)):
            if number and not index:
                continue
            gate.set_voltage(vg)
            run.sleep(settle)
            run.emit(
                vg=vg, vds=vds, ids=drain.measure_current(), ig=gate.measure_current()
            )
