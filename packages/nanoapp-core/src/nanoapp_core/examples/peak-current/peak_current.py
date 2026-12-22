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
        volts, amps = r["v"], r["i"]
        if not amps:
            run.log(f"{r.name} has no points: left out.")
            continue
        # The largest in size, sign kept: -1 mA in reverse is more current than 0.9 mA forward.
        n = max(range(len(amps)), key=lambda k: abs(amps[k]))
        run.emit(run=r.name, v=volts[n], peak=amps[n])
