"""Transfer curve: sweep the gate (up, and optionally back), read the drain and gate currents."""

from nanoapp_sdk import Param, Plot, experiment, kinds

# the analyses of another plugin, by id: "<plugin>:<module>:<object>"
SUGGESTED = tuple(
    f"fet-analyses:fet_analyses:{name}"
    for name in ("threshold_voltage", "transconductance", "gate_leakage")
)


@experiment(
    name="Transfer curve",
    columns={"vg": "V", "vds": "V", "ids": "A", "ig": "A"},
    plots=[
        Plot("vg", "ids", directions=True),
        Plot("vg", "ids", log_y=True, directions=True),
        Plot("vg", "ig", directions=True),
    ],
    in_name=("vds",),
    analyses=SUGGESTED,
)
def transfer_curve(
    run,
    gate: kinds.SourceMeter,
    drain: kinds.SourceMeter,
    vds: float = Param(0.1, unit="V", min=-40, max=40, label="Drain voltage Vds"),
    vg_start: float = Param(-20, unit="V", label="Gate from"),
    vg_stop: float = Param(20, unit="V", label="Gate to"),
    step: float = Param(0.1, unit="V", min=0.001, label="Gate step"),
    sweep_back: bool = Param(False),
    cycles: int = Param(1, min=1, max=50, when=("sweep_back", True)),
    settle: float = Param(0.02, unit="s", min=0, label="Settling time"),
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
