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
    limit: float = Param(
        1e-2,
        unit="A",
        min=1e-9,
        label="Current limit",
        help="The sweep stops at the first reading above it; the source meter itself does not limit the current.",
    ),
    settle: float = Param(
        0.02,
        unit="s",
        min=0,
        label="Settling time",
        help="Wait after each voltage change before reading the current.",
    ),
):
    for n in range(points):
        volts = start + (stop - start) * n / (points - 1)
        smu.set_voltage(volts)
        run.sleep(settle)
        amps = smu.measure_current()
        run.emit(v=volts, i=amps)
        run.progress(n + 1, points)
        if abs(amps) > limit:
            run.log(
                f"Current limit {limit:g} A exceeded at {volts:g} V: sweep stopped."
            )
            break
    # The output goes back to 0 V by itself when the experiment ends, however it ends.


# --8<-- [end:experiment]
