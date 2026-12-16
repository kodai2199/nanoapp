"""FET sweeps: the transfer curve, the output curve and the gate-drain map, over one sweep core."""

import math

from nanoapp_sdk import Column, Heading, Map, Param, Path, Plot, experiment, kinds

from fet_core import count, legs, sets, values, walk

MAX_GATES = 50
MAX_POINTS = 4_000_000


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


def sizes(form):
    """The lines of the map, and the points on each."""
    return (
        count(form.vg_start, form.vg_stop, form.vg_step),
        count(form.vds_start, form.vds_stop, form.vds_step),
    )


def check_size(form):
    lines, per_line = sizes(form)
    if lines * per_line > MAX_POINTS:
        return {
            "vds_step": {
                "en": f"The map would have {lines * per_line} points ({lines} lines "
                f"of {per_line}); the most is {MAX_POINTS}",
                "it": f"La mappa avrebbe {lines * per_line} punti ({lines} linee "
                f"da {per_line}); il massimo è {MAX_POINTS}",
            }
        }


def duration(seconds):
    seconds = round(seconds)
    if seconds < 60:
        return f"{seconds} s"
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} min" + (f" {seconds} s" if seconds else "")
    return f"{minutes // 60} h {minutes % 60} min"


def preview(form):
    lines, per_line = sizes(form)
    time = duration(lines * per_line * form.settle + lines * form.line_settle)
    return [
        {
            "en": f"{lines * per_line} points on {lines} lines",
            "it": f"{lines * per_line} punti su {lines} linee",
        },
        {"en": f"Estimated time: {time}", "it": f"Tempo stimato: {time}"},
    ]


def plan_of(stepper, swept, levels, sweep, settle, level_settle=0, **walking):
    """What a walk sets, as ``plan`` says it: the levels of both roles, the points and the time.

    The time is the settling alone (``walk``'s sleeps); measuring takes more.
    """
    points = len(levels) * len(sweep)
    stepped, set_in_order = sets(levels, sweep, **walking)
    return {
        "levels": {stepper: stepped, swept: set_in_order},
        "seconds": points * settle + len(levels) * level_settle,
        "points": points,
    }


def sweep_range(form):
    """``(start, stop, step)`` of the swept source: the drain's of an output curve, else the gate's."""
    if hasattr(form, "vds_start"):
        return form.vds_start, form.vds_stop, form.vds_step
    return form.vg_start, form.vg_stop, form.step


def sweep_size(form, lines=1):
    """About how many points the legs of a sweep of ``form`` have, before making them."""
    turns = 2 * form.cycles if getattr(form, "sweep_back", False) else 1
    return count(*sweep_range(form)) * turns * lines


def sweep_drawing(form):
    """The way the sweep goes, drawn small beside its direction: its legs, thinned to what a drawing
    takes (10 000 levels); none when the sweep is too large to plan."""
    if sweep_size(form) > MAX_POINTS:
        return []
    sweep = legs(*sweep_range(form), form.sweep_back, form.cycles)
    shown = sweep[:: -(-len(sweep) // 10_000)]
    return [Path(shown + sweep[-1:] if shown[-1:] != sweep[-1:] else shown)]


DIRECTION = Heading("Direction", drawing=sweep_drawing)


def plan_transfer(form):
    if sweep_size(form) > MAX_POINTS:
        return None
    sweep = legs(form.vg_start, form.vg_stop, form.step, form.sweep_back, form.cycles)
    return plan_of("drain", "gate", [form.vds], sweep, form.settle)


def plan_output(form):
    try:
        gates = parse_gate_voltages(form.gate_voltages)
    except GateListError:
        return None  # the check says what is wrong with the list
    if sweep_size(form, len(gates)) > MAX_POINTS:
        return None
    sweep = legs(
        form.vds_start, form.vds_stop, form.vds_step, form.sweep_back, form.cycles
    )
    return plan_of("gate", "drain", gates, sweep, form.settle, form.settle)


def plan_map(form):
    lines, per_line = sizes(form)
    if lines * per_line > MAX_POINTS:
        return None
    return plan_of(
        "gate",
        "drain",
        values(form.vg_start, form.vg_stop, form.vg_step),
        values(form.vds_start, form.vds_stop, form.vds_step),
        form.settle,
        form.line_settle,
        serpentine=form.lines == "serpentine",
        walk_back=form.lines == "raster",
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
    plan=plan_transfer,
    analyses=(
        "fet-analyses:threshold_voltage",
        "fet-analyses:transconductance",
        "fet-analyses:gate_leakage",
    ),
)
def transfer_curve(
    run,
    gate: kinds.SourceMeter,
    drain: kinds.SourceMeter,
    vds: float = Param(
        0.1, unit="V", min=-40, max=40, label="Drain voltage Vds", heading="Drain"
    ),
    vg_start: float = Param(-20, unit="V", label="Gate from", heading="Gate sweep"),
    vg_stop: float = Param(20, unit="V", label="Gate to", heading="Gate sweep"),
    step: float = Param(
        0.1, unit="V", min=0.001, label="Gate step", heading="Gate sweep"
    ),
    sweep_back: bool = Param(False, heading=DIRECTION),
    cycles: int = Param(
        1, min=1, max=50, when=("sweep_back", True), heading=DIRECTION
    ),
    settle: float = Param(
        0.02, unit="s", min=0, label="Settling time", heading="Timing"
    ),
):
    sweep = legs(vg_start, vg_stop, step, sweep_back, cycles)
    for _line, _vds, vg in walk(run, drain, gate, [vds], sweep, settle=settle):
        run.emit(vg=vg, vds=vds, ids=drain.measure_current(), ig=gate.measure_current())


@experiment(
    name="Output curve",
    columns={
        "vds": Column("V"),
        "vg": Column("V"),
        "ids": Column("A"),
        "ig": Column("A"),
    },
    plots=[Plot("vds", "ids", by="vg"), Plot("vds", "ig", by="vg")],
    in_name=("gate_voltages",),
    analyses=("fet-analyses:output_resistance",),
    check=check_gate_voltages,
    plan=plan_output,
)
def output_curve(
    run,
    gate: kinds.SourceMeter,
    drain: kinds.SourceMeter,
    vds_start: float = Param(
        0, unit="V", min=-40, max=40, label="Drain from", heading="Drain"
    ),
    vds_stop: float = Param(
        20, unit="V", min=-40, max=40, label="Drain to", heading="Drain"
    ),
    vds_step: float = Param(
        0.5, unit="V", min=0.001, label="Drain step", heading="Drain"
    ),
    gate_voltages: str = Param(
        "0, 5, 10, 15, 20",
        label="Gate voltages",
        help="Gate voltages, in volts, separated by commas: one drain sweep for each.",
        heading="Gate sweep",
    ),
    sweep_back: bool = Param(False, heading=DIRECTION),
    cycles: int = Param(
        1, min=1, max=50, when=("sweep_back", True), heading=DIRECTION
    ),
    settle: float = Param(
        0.02, unit="s", min=0, label="Settling time", heading="Timing"
    ),
):
    # --8<-- [start:sweeps]
    sweep = legs(vds_start, vds_stop, vds_step, sweep_back, cycles)
    gates = parse_gate_voltages(gate_voltages)
    for _line, vg, vds in walk(
        run, gate, drain, gates, sweep, settle=settle, level_settle=settle
    ):
        run.emit(vds=vds, vg=vg, ids=drain.measure_current(), ig=gate.measure_current())
    # --8<-- [end:sweeps]


@experiment(
    name="Gate–drain map",
    columns={"vg": "V", "vds": "V", "ids": "A", "ig": "A", "line": ""},
    plots=[
        Map("vds", "vg", "ids", scale="symmetric"),
        Map("vds", "vg", "ig", scale="symmetric"),
        Plot("vds", "ids", by="vg"),
    ],
    in_name=("vg_start", "vg_stop"),
    check=check_size,
    confirm=preview,
    plan=plan_map,
)
def gate_drain_map(
    run,
    gate: kinds.SourceMeter,
    drain: kinds.SourceMeter,
    vg_start: float = Param(-20, unit="V", label="Gate from", heading="Gate"),
    vg_stop: float = Param(20, unit="V", label="Gate to", heading="Gate"),
    vg_step: float = Param(1, unit="V", min=0.001, label="Gate step", heading="Gate"),
    vds_start: float = Param(0, unit="V", label="Drain from", heading="Drain"),
    vds_stop: float = Param(1, unit="V", label="Drain to", heading="Drain"),
    vds_step: float = Param(
        0.05, unit="V", min=0.0001, label="Drain step", heading="Drain"
    ),
    lines: str = Param(
        "raster",
        choices=["raster", "serpentine"],
        label="Lines",
        help="Raster sweeps the drain the same way on every line and walks it back "
        "to its start between lines; serpentine sweeps back and forth.",
        heading="Lines",
    ),
    settle: float = Param(
        0.02, unit="s", min=0, label="Settling time", heading="Timing"
    ),
    line_settle: float = Param(
        0.5, unit="s", min=0, label="Settling time per line", heading="Timing"
    ),
):
    for line, vg, vds in walk(
        run,
        gate,
        drain,
        values(vg_start, vg_stop, vg_step),
        values(vds_start, vds_stop, vds_step),
        settle=settle,
        level_settle=line_settle,
        serpentine=lines == "serpentine",
        walk_back=lines == "raster",
    ):
        run.emit(
            vg=vg,
            vds=vds,
            ids=drain.measure_current(),
            ig=gate.measure_current(),
            line=line,
        )
