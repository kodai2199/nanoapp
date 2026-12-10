# --8<-- [start:imports]
from nanoapp_sdk import Column, Param, experiment, kinds
# --8<-- [end:imports]


# --8<-- [start:experiment]
@experiment(
    name="IV curve",
    columns={
        "v": Column("V", label="Voltage"),
        "i": Column("A", label="Current"),
    },
    plots=[("v", "i")],
)
def iv_curve(
    run,
    smu: kinds.SourceMeter,
    start: float = Param(
        -1.0,
        unit="V",
        min=-100,
        max=100,
        label="Start voltage",
        help="Voltage of the first point.",
    ),
    stop: float = Param(
        0.9,
        unit="V",
        min=-100,
        max=100,
        label="Stop voltage",
        help="Voltage of the last point.",
    ),
    points: int = Param(
        39,
        min=2,
        max=10000,
        label="Points",
        help="How many voltages to measure, the first and the last included.",
    ),
):
    for n in range(points):
        volts = start + (stop - start) * n / (points - 1)
        smu.set_voltage(volts)
        run.emit(v=volts, i=smu.measure_current())
    # The output goes back to 0 V by itself when the experiment ends, however it ends.


# --8<-- [end:experiment]
