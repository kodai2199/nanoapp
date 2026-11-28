"""Test-only experiments, each a few lines, for the session tests."""

import time

from nanoapp_sdk import LimitError, Param, experiment, roles


class Thermometer(roles.Role):
    """A role no test driver plays."""

    methods = ("read_temperature",)


@experiment(name="Sweep", columns={"vg": "V", "vd": "V", "i": "A"})
def sweep(
    run,
    gate: roles.SourceMeter,
    drain: roles.SourceMeter,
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
    gate: roles.SourceMeter,
    drain: roles.SourceMeter,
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
def divides(run, gate: roles.SourceMeter, drain: roles.SourceMeter):
    run.emit(vg=1.0)
    run.emit(vg=1 / 0)


@experiment(name="Beyond", columns={"vg": "V"})
def beyond(run, gate: roles.SourceMeter, drain: roles.SourceMeter):
    gate.set_voltage(1000)


@experiment(name="Catches limit", columns={"caught": ""})
def catches_limit(run, gate: roles.SourceMeter, drain: roles.SourceMeter):
    try:
        gate.set_voltage(1000)
    except LimitError:
        run.emit(caught="LimitError was caught")


@experiment(name="Swallows", columns={"vg": "V"})
def swallows(run, gate: roles.SourceMeter, drain: roles.SourceMeter):
    while True:
        try:
            gate.set_voltage(1.0)
            run.emit(vg=1.0)
            run.sleep(0.01)
            gate.set_voltage(0.0)
        except Exception:
            pass


@experiment(name="Ignores stop", columns={"vg": "V"})
def ignores_stop(run, gate: roles.SourceMeter, drain: roles.SourceMeter):
    run.emit(vg=0.0)
    while True:
        time.sleep(0.01)


@experiment(name="Prints", columns={"vg": "V"})
def prints(run, gate: roles.SourceMeter, drain: roles.SourceMeter):
    print("hello from the experiment")
    run.emit(vg=0.0)


@experiment(name="Asks", columns={"idn": ""})
def asks(run, inst: roles.Raw):
    run.emit(idn=inst.query("*IDN?"))


@experiment(name="Needs a stage", columns={"t": "K"})
def needs_stage(run, stage: Thermometer):
    run.emit(t=stage.read_temperature())
