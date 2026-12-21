"""Test-only experiments, each a few lines, for the session tests."""

import time

from nanoapp_sdk import Heading, LimitError, Param, Path, experiment, kinds


class Thermometer(kinds.Kind):
    """A role no test driver plays."""

    methods = ("read_temperature",)


@experiment(name="Sweep", columns={"vg": "V", "vd": "V", "i": "A"})
def sweep(
    run,
    gate: kinds.SourceMeter,
    drain: kinds.SourceMeter,
    start: float = Param(0.0, unit="V"),
    stop: float = Param(2.0, unit="V"),
    step: float = Param(0.5, unit="V", min=0.001),
    drain_v: float = Param(0.1, unit="V", min=-1, max=1),
):
    drain.set_voltage(drain_v)
    for vg in run.sweep(start, stop, step):
        gate.set_voltage(vg)
        run.emit(vg=vg, vd=drain_v, i=drain.measure_current())


@experiment(
    name="Tagged",
    columns={"vg": "V", "vd": "V", "i": "A"},
    plots=[("vg", "i")],
    in_name=("drain_v",),
)
def tagged(
    run,
    gate: kinds.SourceMeter,
    drain: kinds.SourceMeter,
    start: float = Param(0.0, unit="V"),
    stop: float = Param(2.0, unit="V"),
    step: float = Param(0.5, unit="V", min=0.001),
    drain_v: float = Param(0.1, unit="V", min=-1, max=1),
):
    drain.set_voltage(drain_v)
    for vg in run.sweep(start, stop, step):
        gate.set_voltage(vg)
        run.emit(vg=vg, vd=drain_v, i=drain.measure_current())


@experiment(name="Divides", columns={"vg": "V"})
def divides(run, gate: kinds.SourceMeter, drain: kinds.SourceMeter):
    run.emit(vg=1.0)
    run.emit(vg=1 / 0)


class Sorry(Exception):
    """An error with its Italian words, as plugins give them."""

    it = "mi dispiace"


@experiment(name="Says sorry", columns={"vg": "V"})
def says_sorry(run):
    raise Sorry("sorry")


@experiment(name="Beyond", columns={"vg": "V"})
def beyond(run, gate: kinds.SourceMeter, drain: kinds.SourceMeter):
    gate.set_voltage(1000)


@experiment(name="Catches limit", columns={"caught": ""})
def catches_limit(run, gate: kinds.SourceMeter, drain: kinds.SourceMeter):
    try:
        gate.set_voltage(1000)
    except LimitError:
        run.emit(caught="LimitError was caught")


@experiment(name="Swallows", columns={"vg": "V"})
def swallows(run, gate: kinds.SourceMeter, drain: kinds.SourceMeter):
    while True:
        try:
            gate.set_voltage(1.0)
            run.emit(vg=1.0)
            run.sleep(0.01)
            gate.set_voltage(0.0)
        except Exception:
            pass


@experiment(name="Ignores stop", columns={"vg": "V"})
def ignores_stop(run, gate: kinds.SourceMeter, drain: kinds.SourceMeter):
    run.emit(vg=0.0)
    while True:
        time.sleep(0.01)


@experiment(name="Prints", columns={"vg": "V"})
def prints(run, gate: kinds.SourceMeter, drain: kinds.SourceMeter):
    print("hello from the experiment")
    run.emit(vg=0.0)


@experiment(name="Asks", columns={"idn": ""})
def asks(run, inst: kinds.Raw):
    run.emit(idn=inst.query("*IDN?"))


@experiment(name="Needs a stage", columns={"t": "K"})
def needs_stage(run, stage: Thermometer):
    run.emit(t=stage.read_temperature())


def sweep_plan(form):
    """The gate's levels, the drain's one, and a made-up half a second a point."""
    count = int((form.stop - form.start) / form.step) + 1
    gate = [form.start + n * form.step for n in range(count)]
    return {
        "levels": {"gate": gate, "drain": [form.drain_v]},
        "seconds": 0.5 * count,
        "points": count,
    }


@experiment(name="Planned", columns={"vg": "V"}, plan=sweep_plan)
def planned(
    run,
    gate: kinds.SourceMeter,
    drain: kinds.SourceMeter,
    start: float = Param(0.0, unit="V"),
    stop: float = Param(2.0, unit="V"),
    step: float = Param(0.5, unit="V", min=0.001),
    drain_v: float = Param(0.1, unit="V", min=-1, max=1),
):
    drain.set_voltage(drain_v)
    for vg in run.sweep(start, stop, step):
        gate.set_voltage(vg)
        run.emit(vg=vg)


def sweep_drawing(form):
    """A solid path up to `stop` and a dashed one back."""
    return [Path([form.start, form.stop]), Path([form.stop, form.start], dashed=True)]


@experiment(
    name="Drawn",
    columns={"vg": "V"},
    plan=sweep_plan,
    drawing=lambda form: [Path([form.drain_v])],
)
def drawn(
    run,
    gate: kinds.SourceMeter,
    drain: kinds.SourceMeter,
    start: float = Param(
        0.0, unit="V", heading=Heading("Sweep", drawing=sweep_drawing)
    ),
    stop: float = Param(2.0, unit="V", heading="Sweep"),
    step: float = Param(0.5, unit="V", min=0.001),
    drain_v: float = Param(0.1, unit="V", min=-1, max=1),
):
    run.emit(vg=start)


from nanoapp_sdk import File, FromFile, Noted  # noqa: E402


def _from_file(form, new):
    rows = form.table.data.decode().split()
    fields = {"mode": FromFile(choices=rows, value=rows[0] if new else None)}
    return Noted(
        fields, {"table": {"en": f"{len(rows)} rows", "it": f"{len(rows)} righe"}}
    )


def _check_mode(form):
    return Noted(None, {"mode": f"mode is {form.mode}"})


@experiment(name="Reads a file", columns={"vg": "V"}, check=_check_mode)
def reads_file(
    run,
    table: File = Param(
        suffixes=(".csv",), heading=Heading("Table", from_file=("table", _from_file))
    ),
    mode: str = Param("a", heading="Table"),
):
    run.emit(vg=0.0)
