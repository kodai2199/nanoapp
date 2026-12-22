import math

from nanoapp_sdk import Column, Inputs, analysis


@analysis(
    name="Peak current",
    columns={
        "run": "",
        "v": Column("V", label="At voltage"),
        "peak": Column("A", label="Peak current"),
    },
)
def peak_current(run, runs=Inputs(v="V", i="A")):
    for r in runs:
        # A point that was not measured (None or nan) is not a current: leave it out.
        points = [
            (v, i)
            for v, i in zip(r["v"], r["i"])
            if all(x is not None and math.isfinite(x) for x in (v, i))
        ]
        if not points:
            run.log(f"{r.name} has no measured points: left out.")
            continue
        # The largest in size, sign kept: -1 mA in reverse is more current than 0.9 mA forward.
        volts, amps = max(points, key=lambda point: abs(point[1]))
        run.emit(run=r.name, v=volts, peak=amps)
