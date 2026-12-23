"""Test-only experiments for kept channels (M6.4): each a few lines."""

import os
import time

from nanoapp_sdk import File, Heading, Layout, Param, Plot, Role, experiment, kinds


class DCMeter(kinds.Kind):
    """The file meter's DC meter, by name."""

    methods = ("meter_voltage", "end_meter", "set_voltage", "measure_voltage")
    safe = "end_meter"
    at_end = ("zero",)


@experiment(name="Meter pokes", columns={"v": "V"})
def meter_pokes(run, poked: DCMeter, volts: float = Param(0.1)):
    try:
        if volts:
            poked.set_voltage(volts)
    except Exception:
        pass
    run.emit(v=0.0)


# --8<-- [start:at_end]
@experiment(name="Keeps the gate on", columns={"vg": "V"})
def keeps_gate(
    run,
    gate: kinds.SourceMeter = Role(at_end=("keep", "zero")),
    drain: kinds.SourceMeter = Role(),
    level: float = Param(0.5, unit="V"),
):
    drain.set_voltage(0.1)
    gate.set_voltage(level)
    run.emit(vg=level)


# --8<-- [end:at_end]


@experiment(name="Keeps the gate, then waits", columns={"vg": "V"})
def keeps_then_waits(
    run,
    gate: kinds.SourceMeter = Role(at_end=("keep", "zero")),
    drain: kinds.SourceMeter = Role(),
    level: float = Param(0.5, unit="V"),
):
    gate.set_voltage(level)
    run.emit(vg=level)
    run.sleep(120)  # until the user stops it


@experiment(name="Keeps the gate, then fails", columns={"vg": "V"})
def keeps_then_fails(
    run,
    gate: kinds.SourceMeter = Role(at_end=("keep", "zero")),
    drain: kinds.SourceMeter = Role(),
    level: float = Param(0.5, unit="V"),
):
    gate.set_voltage(level)
    run.emit(vg=level)
    raise RuntimeError("the author's code broke")


@experiment(name="Keeps the gate, then the instrument refuses", columns={"vg": "V"})
def keeps_then_instrument_error(
    run,
    gate: kinds.SourceMeter = Role(at_end=("keep", "zero")),
    drain: kinds.SourceMeter = Role(),
    level: float = Param(0.5, unit="V"),
):
    gate.set_voltage(level)
    run.emit(vg=level)
    gate.set_voltage(1000)  # beyond the instrument's limit


@experiment(name="Keeps the gate, then the process dies", columns={"vg": "V"})
def keeps_then_dies(
    run,
    gate: kinds.SourceMeter = Role(at_end=("keep", "zero")),
    drain: kinds.SourceMeter = Role(),
    level: float = Param(0.5, unit="V"),
):
    gate.set_voltage(level)
    run.emit(vg=level)
    os._exit(3)


@experiment(name="Keeps the gate, then keeps calling", columns={"vg": "V"})
def keeps_then_calls(
    run,
    gate: kinds.SourceMeter = Role(at_end=("keep", "zero")),
    drain: kinds.SourceMeter = Role(),
    level: float = Param(0.5, unit="V"),
):
    for _ in range(2000):  # a lost driver is found by a call
        gate.set_voltage(level)
        run.emit(vg=level)
        run.sleep(0.05)


@experiment(name="Keeps both channels, waits", columns={"vg": "V"})
def keeps_both_then_waits(
    run,
    gate: kinds.SourceMeter = Role(at_end=("keep", "zero")),
    drain: kinds.SourceMeter = Role(at_end=("keep", "zero")),
    level: float = Param(0.5, unit="V"),
):
    drain.set_voltage(0.1)
    gate.set_voltage(level)
    run.emit(vg=level)
    run.sleep(120)  # until it stops


@experiment(name="Keeps both channels, ends by itself", columns={"vg": "V"})
def keeps_both_then_ends(
    run,
    gate: kinds.SourceMeter = Role(at_end=("keep", "zero")),
    drain: kinds.SourceMeter = Role(at_end=("keep", "zero")),
    level: float = Param(0.5, unit="V"),
):
    drain.set_voltage(0.1)
    gate.set_voltage(level)
    run.emit(vg=level)
    run.sleep(4)  # no call to an instrument: a driver killed now is found by `safe`


@experiment(name="Uses the drain only", columns={"vd": "V"})
def uses_drain(run, drain: kinds.SourceMeter):
    drain.set_voltage(0.1)
    run.emit(vd=0.1)


@experiment(name="Uses the gate", columns={"vg": "V"})
def uses_gate(run, gate: kinds.SourceMeter, level: float = Param(0.2, unit="V")):
    gate.set_voltage(level)
    run.emit(vg=level)


def _never(form):
    return {form.field("level"): "this form is never right"}


@experiment(name="Refused", columns={"vg": "V"}, check=_never)
def refused(
    run,
    gate: kinds.SourceMeter,
    drain: kinds.SourceMeter,
    level: float = Param(0.3, unit="V"),
):
    gate.set_voltage(level)


def _facts(form):
    """Refuse always, saying the facts the gate's pick carries: a test reads them back."""
    gate = form.gate
    on = {k: v["on"] for k, v in gate.switches.items()}
    return {form.field("gate"): f"{gate.model}|{on}|{dict(gate.limits)}"}


@experiment(name="Facts", columns={"vg": "V"}, check=_facts)
def facts(run, gate: kinds.SourceMeter):
    gate.set_voltage(0.0)


class _Unchecked(Layout):
    """A layout whose ``check`` hands back what it was given, unchecked.

    The start's check accepts it; the run, which reads the columns and plots again, refuses it
    before the experiment function: a run accepted at the start that never ran.
    """

    def check(self):
        return self


def _flaky(form):
    return _Unchecked({"vg": "V"}, plots=[("vg", "missing")])


@experiment(name="Flaky layout", layout=_flaky)
def flaky_layout(run, gate: kinds.SourceMeter):
    gate.set_voltage(0.4)


@experiment(
    name="Laid out",
    layout=lambda form: Layout({"vg": "V"}, plots=[Plot("vg", "vg")]),
)
def laid_out(run, gate: kinds.SourceMeter):
    gate.set_voltage(0.3)
    run.emit(vg=0.3)


def _styled(form):
    return Layout(
        {"vg": "V", "ids": "A", "ig": "A", "step": ""},
        plots=[
            Plot(
                "vg",
                "ids",
                y2="ig",
                by="step",
                last=300,
                title={"en": "Styled", "it": "Con stile"},
                style="both",
            )
        ],
    )


@experiment(name="Styled layout", layout=_styled)
def styled_layout(run, gate: kinds.SourceMeter):
    for level in (0.1, 0.2, 0.3):
        gate.set_voltage(level)
        run.emit(vg=level, ids=level * 1e-6, ig=level * 1e-9, step=round(level * 10))


def _explodes(form):
    raise ValueError("the author's check broke")


@experiment(name="Check raises", columns={"vg": "V"}, check=_explodes)
def check_raises(run, gate: kinds.SourceMeter):
    gate.set_voltage(0.1)


def _hangs(form):
    time.sleep(30)


@experiment(name="Check hangs", columns={"vg": "V"}, check=_hangs)
def check_hangs(run, gate: kinds.SourceMeter):
    gate.set_voltage(0.1)


def _slow_fill(form, new):
    time.sleep(30)


@experiment(name="File hook hangs", columns={"vg": "V"})
def file_hangs(
    run,
    table: File = Param(
        suffixes=(".csv",), heading=Heading("Table", from_file=("table", _slow_fill))
    ),
    mode: str = Param("a", heading="Table"),
):
    pass


@experiment(name="No instrument", columns={"x": ""})
def no_roles(run):
    run.emit(x=1)
