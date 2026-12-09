"""Output curve: for each gate voltage in a list, sweep the drain and read the drain current."""

import math

from nanoapp_sdk import Column, Param, Plot, experiment, kinds

MAX_GATES = 50


class GateListError(ValueError):
    """What is wrong with the gate list, in English (the message) and Italian (``it``)."""

    def __init__(self, en, it):
        super().__init__(en)
        self.it = it


EXAMPLE = "for example 0, 5, 10"
ESEMPIO = "per esempio 0, 5, 10"


def parse_gate_voltages(text):
    """The numbers of a comma-separated list; GateListError says what is wrong with it."""
    values = []
    for piece in str(text).split(","):
        piece = piece.strip()
        if not piece:
            raise GateListError(
                f"empty entry: write numbers separated by commas, {EXAMPLE}",
                f"voce vuota: servono numeri separati da virgole, {ESEMPIO}",
            )
        try:
            value = float(piece)
        except ValueError:
            raise GateListError(
                f"'{piece}' is not a number: write numbers separated by commas, {EXAMPLE}",
                f"'{piece}' non è un numero: servono numeri separati da virgole, {ESEMPIO}",
            ) from None
        if not math.isfinite(value):
            raise GateListError(
                f"'{piece}' is not a finite number",
                f"'{piece}' non è un numero finito",
            )
        values.append(value)
    if len(values) > MAX_GATES:
        raise GateListError(
            f"at most {MAX_GATES} gate voltages; got {len(values)}",
            f"al massimo {MAX_GATES} tensioni di gate; ne sono state scritte {len(values)}",
        )
    return values


def check_gate_voltages(form):
    try:
        parse_gate_voltages(form.gate_voltages)
    except GateListError as error:
        return {"gate_voltages": {"en": str(error), "it": error.it}}


@experiment(
    name={"en": "Output curve", "it": "Curva di uscita"},
    columns={
        "vds": Column("V", label={"en": "Vds", "it": "Vds"}),
        "vg": Column("V", label={"en": "Vg", "it": "Vg"}),
        "ids": Column("A", label={"en": "Ids", "it": "Ids"}),
        "ig": Column("A", label={"en": "Ig", "it": "Ig"}),
    },
    plots=[Plot("vds", "ids", by="vg"), Plot("vds", "ig", by="vg")],
    in_name=("gate_voltages",),
    analyses=("Output resistance",),
    check=check_gate_voltages,
)
def output_curve(
    run,
    gate: kinds.SourceMeter,
    drain: kinds.SourceMeter,
    vds_start: float = Param(
        0,
        unit="V",
        min=-40,
        max=40,
        label={"en": "Drain from", "it": "Drain da"},
    ),
    vds_stop: float = Param(
        20,
        unit="V",
        min=-40,
        max=40,
        label={"en": "Drain to", "it": "Drain a"},
    ),
    vds_step: float = Param(
        0.5,
        unit="V",
        min=0.001,
        label={"en": "Drain step", "it": "Passo del drain"},
    ),
    gate_voltages: str = Param(
        "0, 5, 10, 15, 20",
        label={"en": "Gate voltages", "it": "Tensioni di gate"},
        help={
            "en": "Gate voltages, in volts, separated by commas: one drain sweep for each.",
            "it": "Tensioni di gate, in volt, separate da virgole: uno sweep del drain per ciascuna.",
        },
    ),
    settle: float = Param(
        0.02,
        unit="s",
        min=0,
        label={"en": "Settling time", "it": "Tempo di assestamento"},
    ),
):
    for vg in parse_gate_voltages(gate_voltages):
        gate.set_voltage(vg)
        run.sleep(settle)
        for vds in run.sweep(vds_start, vds_stop, vds_step):
            drain.set_voltage(vds)
            run.sleep(settle)
            run.emit(
                vds=vds, vg=vg, ids=drain.measure_current(), ig=gate.measure_current()
            )
