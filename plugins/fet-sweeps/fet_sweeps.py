"""FET sweeps: the transfer curve, the output curve and the gate-drain map, over one sweep core."""

import math
import re

from nanoapp_sdk import (
    Column,
    Experiment,
    Heading,
    Line,
    Map,
    Param,
    Path,
    Plot,
    Role,
    experiment,
    kinds,
)

from fet_core import count, legs, sets, values, walk

# the four quantities of a sweep, named as the screen writes them (V_g: V with a g below)
NAMES = {
    "vg": Column("V", label="V_g"),
    "vds": Column("V", label="V_ds"),
    "ids": Column("A", label="i_ds"),
    "ig": Column("A", label="i_g"),
}


def against(y, x, log=False):
    """A plot's title as the card words it by default, ``y`` against ``x``, in both languages."""
    y_name = f"|{NAMES[y].label}|" if log else NAMES[y].label
    return {
        "en": f"{y_name} against {NAMES[x].label}",
        "it": f"{y_name} in funzione di {NAMES[x].label}",
    }


MAX_GATES = 50
MAX_POINTS = 4_000_000


class GateListError(ValueError):
    """What is wrong with the gate list, in English (the message) and Italian (``it``)."""

    def __init__(self, en, it):
        super().__init__(en)
        self.it = it


EXAMPLE = "for example 0, 5, 10"
ESEMPIO = "per esempio 0, 5, 10"


def two_ways(pieces):
    """Whether commas may be decimal ones, by the rule of the app's series: with no space after
    them they are a list only from three numbers up, or when every number has its point."""
    tight = [not piece[:1].isspace() for piece in pieces[1:]]
    if not any(tight) or all("." in piece for piece in pieces):
        return False
    grouped = any(re.match(r"0\d", piece) for piece in pieces[1:])  # 1,000,000
    return not all(tight) or len(tight) == 1 or grouped


def parse_gate_voltages(text):
    """The numbers of a list, separated by commas or by semicolons (then a comma may be the
    decimal one); GateListError says what is wrong with it."""
    values = []
    pieces = str(text).split(";" if ";" in str(text) else ",")
    if ";" not in str(text) and all(pieces) and two_ways(pieces):
        listed = "; ".join(piece.strip() for piece in pieces)
        whole = re.fullmatch(r"\s*[+-]?\d+,\d+\s*", str(text))
        one = str(text).strip().replace(",", ".") if whole else "0.5"
        raise GateListError(
            f"'{text}' can be read in two ways: write {one} for one voltage, {listed} for a list",
            f"'{text}' si può leggere in due modi: {one} è una tensione, {listed} una lista",
        )
    for piece in pieces:
        piece = piece.strip()
        if not piece:
            raise GateListError(
                f"empty entry: write numbers separated by commas, {EXAMPLE}",
                f"voce vuota: servono numeri separati da virgole, {ESEMPIO}",
            )
        try:
            value = float(piece.replace(",", "."))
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
    """The lines of the map, and the points on each (both legs of an up and back line)."""
    per_line = count(form.vds_start, form.vds_stop, form.vds_step)
    if form.lines == "up_and_back":
        per_line = 2 * per_line - 1  # the top is set once
    return count(form.vg_start, form.vg_stop, form.vg_step), per_line


def drain_sweep(form):
    """What the drain is set to at each gate level: its values, and with up and back the way back."""
    start, stop, step = form.vds_start, form.vds_stop, form.vds_step
    return legs(start, stop, step, form.lines == "up_and_back")


def map_walk(form):
    """How ``walk`` takes the lines of the map: the arguments that say it."""
    return {
        "serpentine": form.lines == "serpentine",
        "walk_back": form.lines == "raster",
    }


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
        drain_sweep(form),
        form.settle,
        form.line_settle,
        **map_walk(form),
    )


def lines_drawing(form):
    """The drain's levels over the first three gate lines, as the run sets them: raster up, walk back,
    up; serpentine up, down, up; up and back up and down at each line. None when too large to plan."""
    lines, per_line = sizes(form)
    if lines * per_line > MAX_POINTS:
        return []
    gates = values(form.vg_start, form.vg_stop, form.vg_step)[:3]
    swept = sets(gates, drain_sweep(form), **map_walk(form))[1]
    shown = swept[:: -(-len(swept) // 10_000)]
    return [Path(shown + swept[-1:] if shown[-1:] != swept[-1:] else shown)]


@experiment(
    name="Transfer curve",
    columns=NAMES,
    plots=[
        Plot("vg", "ids", directions=True, title=against("ids", "vg")),
        Plot(
            "vg",
            "ids",
            log_y=True,
            directions=True,
            title=against("ids", "vg", log=True),
        ),
        Plot("vg", "ig", directions=True, title=against("ig", "vg")),
    ],
    in_name=("vds",),
    analyses=(
        "fet-analyses:threshold_voltage",
        "fet-analyses:transconductance",
        "fet-analyses:gate_leakage",
    ),
)
class transfer_curve(Experiment):
    gate: kinds.SourceMeter = Role()
    drain: kinds.SourceMeter = Role()
    vds: float = Param(0.1, unit="V", min=-40, max=40, label="Drain voltage V_ds")
    settle: float = Param(0.02, unit="s", min=0, label="Settling time")
    sweep_back: bool = Param(False)
    cycles: int = Param(1, min=1, max=50, when=("sweep_back", True))
    vg_start: float = Param(-20, unit="V", label="Gate from")
    vg_stop: float = Param(20, unit="V", label="Gate to")
    step: float = Param(0.1, unit="V", min=0.001, label="Gate step")

    drain_heading = Heading("Drain", [vds])
    timing = Heading("Timing", [settle])
    direction = Heading("Direction", [sweep_back, cycles], drawing=sweep_drawing)
    gate_sweep = Heading("Gate sweep", [Line(vg_start, vg_stop, step)])

    def plan(self):
        return plan_transfer(self)

    def measure(self, run):
        sweep = legs(
            self.vg_start, self.vg_stop, self.step, self.sweep_back, self.cycles
        )
        for _line, _vds, vg in walk(
            run, self.drain, self.gate, [self.vds], sweep, settle=self.settle
        ):
            run.emit(
                vg=vg,
                vds=self.vds,
                ids=self.drain.measure_current(),
                ig=self.gate.measure_current(),
            )


@experiment(
    name="Output curve",
    columns={name: NAMES[name] for name in ("vds", "vg", "ids", "ig")},
    plots=[
        Plot("vds", "ids", by="vg", title=against("ids", "vds")),
        Plot("vds", "ig", by="vg", title=against("ig", "vds")),
    ],
    in_name=("gate_voltages",),
    analyses=("fet-analyses:output_resistance",),
)
class output_curve(Experiment):
    gate: kinds.SourceMeter = Role()
    drain: kinds.SourceMeter = Role()
    settle: float = Param(0.02, unit="s", min=0, label="Settling time")
    sweep_back: bool = Param(False)
    cycles: int = Param(1, min=1, max=50, when=("sweep_back", True))
    vds_start: float = Param(0, unit="V", min=-40, max=40, label="Drain from")
    vds_stop: float = Param(20, unit="V", min=-40, max=40, label="Drain to")
    vds_step: float = Param(0.5, unit="V", min=0.001, label="Drain step")
    gate_voltages: str = Param(
        "0, 5, 10, 15, 20",
        label="Gate voltages",
        help="Gate voltages, in volts, separated by commas: one drain sweep for each.",
    )

    timing = Heading("Timing", [settle])
    direction = Heading("Direction", [sweep_back, cycles], drawing=sweep_drawing)
    drain_heading = Heading("Drain", [Line(vds_start, vds_stop, vds_step)])
    gate_sweep = Heading("Gate sweep", [gate_voltages])

    def check(self):
        return check_gate_voltages(self)

    def plan(self):
        return plan_output(self)

    def measure(self, run):
        # --8<-- [start:sweeps]
        sweep = legs(
            self.vds_start, self.vds_stop, self.vds_step, self.sweep_back, self.cycles
        )
        gates = parse_gate_voltages(self.gate_voltages)
        for _line, vg, vds in walk(
            run,
            self.gate,
            self.drain,
            gates,
            sweep,
            settle=self.settle,
            level_settle=self.settle,
        ):
            run.emit(
                vds=vds,
                vg=vg,
                ids=self.drain.measure_current(),
                ig=self.gate.measure_current(),
            )
        # --8<-- [end:sweeps]


@experiment(
    name="Gate–drain map",
    columns={**NAMES, "line": "", "leg": ""},
    plots=[
        # each draws the leg the plot card chooses (an up and back run's `leg` column)
        Map("vds", "vg", "ids", scale="symmetric", leg="leg"),
        Map("vds", "vg", "ig", scale="symmetric", leg="leg"),
        Plot("vds", "ids", by="vg", leg="leg", title=against("ids", "vds")),
        Plot("vg", "ids", by="vds", leg="leg", title=against("ids", "vg")),
    ],
    in_name=("vg_start", "vg_stop"),
)
class gate_drain_map(Experiment):
    gate: kinds.SourceMeter = Role()
    drain: kinds.SourceMeter = Role()
    lines: str = Param(
        "raster",
        choices=["raster", "serpentine", "up_and_back"],
        choice_labels={
            "raster": "Raster",
            "serpentine": "Serpentine",
            "up_and_back": "Up and back",
        },
        label="Lines",
        help="Raster sweeps the drain the same way on every line and walks it back "
        "to its start between lines; serpentine sweeps back and forth; up and back "
        "sweeps the drain from its start to its end and back at each gate level, and "
        "gives two maps, one for the way up and one for the way back.",
    )
    settle: float = Param(0.02, unit="s", min=0, label="Settling time")
    line_settle: float = Param(0.5, unit="s", min=0, label="Settling time per line")
    vg_start: float = Param(-20, unit="V", label="Gate from")
    vg_stop: float = Param(20, unit="V", label="Gate to")
    vg_step: float = Param(1, unit="V", min=0.001, label="Gate step")
    vds_start: float = Param(0, unit="V", label="Drain from")
    vds_stop: float = Param(1, unit="V", label="Drain to")
    vds_step: float = Param(0.05, unit="V", min=0.0001, label="Drain step")

    lines_heading = Heading("Lines", [lines], drawing=lines_drawing)
    timing = Heading("Timing", [settle, line_settle])
    gate_heading = Heading("Gate", [Line(vg_start, vg_stop, vg_step)])
    drain_heading = Heading("Drain", [Line(vds_start, vds_stop, vds_step)])

    def check(self):
        return check_size(self)

    def confirm(self):
        return preview(self)

    def plan(self):
        return plan_map(self)

    def measure(self, run):
        sweep = drain_sweep(self)
        ups = count(self.vds_start, self.vds_stop, self.vds_step)
        for number, (line, vg, vds) in enumerate(
            walk(
                run,
                self.gate,
                self.drain,
                values(self.vg_start, self.vg_stop, self.vg_step),
                sweep,
                settle=self.settle,
                level_settle=self.line_settle,
                **map_walk(self),
            )
        ):
            # the first `ups` points of an up and back line go up; any other run has no leg
            leg = ""
            if self.lines == "up_and_back":
                leg = "up" if number % len(sweep) < ups else "back"
            run.emit(
                vg=vg,
                vds=vds,
                ids=self.drain.measure_current(),
                ig=self.gate.measure_current(),
                line=line,
                leg=leg,
            )
