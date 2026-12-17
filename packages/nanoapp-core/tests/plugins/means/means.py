"""Test analyses: the mean of a column per run, one that raises, one that is slow, one that dies."""

import os

from nanoapp_sdk import Param, Plot, Inputs, analysis


@analysis(
    name={"en": "Mean current", "it": "Corrente media"},
    columns={"run": "", "sample": "", "mean": "A", "vds": "V"},
    plots=[Plot("run", "mean")],
)
def mean(
    run,
    runs=Inputs(vg="V", ids="A", vds=("V", None), min=1),
    scale: float = Param(1.0, min=0.0),
    length: float | None = Param(None, unit="m", remember="sample"),
):
    for r in runs:
        values = r["ids"]
        run.emit(
            run=r.name,
            sample=r.sample or "",
            mean=sum(values) / len(values) * scale,
            vds=r.value("vds") or 0.0,
        )
    run.log(f"{len(runs)} runs read")
    if length is None:
        run.log("No channel length given.")


@analysis(name="Lengths", columns={"run": "", "length": "m"}, plots=[])
def lengths(
    run,
    runs=Inputs(vg="V", ids="A", min=1),
    length: float | None = Param(None, unit="m", remember="sample"),
):
    for r in runs:
        run.emit(run=r.name, length=-1.0 if length is None else length)


@analysis(name="Breaks", columns={"x": ""}, plots=[])
def breaks(run, runs=Inputs(vg="V")):
    run.emit(x=1.0)
    raise RuntimeError("the analysis broke")


@analysis(name="Slow", columns={"n": ""}, plots=[])
def slow(run, runs=Inputs(vg="V")):
    run.log("slow: started")
    for n in range(10_000):
        run.check()
        run.emit(n=float(n))
        run.sleep(0.02)


@analysis(name="Crashes", columns={"x": ""}, plots=[])
def crashes(run, runs=Inputs(vg="V")):
    os._exit(3)
