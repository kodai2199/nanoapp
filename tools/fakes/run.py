"""Private: a fake run controller, queue and experiments list for the run pictures and the screen
tests only; the app never imports it.

Fixed views and no worker. Nothing here opens an instrument or starts a process; every view is plain
data from `nanoapp_core` (`Offer`, `RunSnapshot`, `QueueView`), each one a view the core could produce
(`tests/core/test_run_fake.py`). A state is a `Scene`; `seams(name)` turns one into what the context takes
(`control_factory`, `queue_factory`) and names the `tools.fakes.instruments` state that goes with it.

`FakeControl` and `FakeQueue` are the other kind: bridge tests drive them (`show`, `end`, gates, refusals)
and read what the bridge asked. `StillControl` and `StillQueue` are the frozen kind: they only replay
a scene, and `StillControl` is a `FakeControl` that keeps its recording and its listeners.

`leaving-*` states (a run or entries waiting while the project is left) are states of the `Run`
bridge, not of a control: the scene says what the sheet should be (`leaving`), and `Seams.drive(run)`
asks the question the way a way out does, once the run and the queue were read.
"""

import hashlib
import itertools
import math
import threading
import time
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from nanoapp_core import names
from nanoapp_core.errors import RunRefused
from nanoapp_core import plugins
from nanoapp_core.experiments import Offer, check_parameter_specs, driver_kind_labels
from nanoapp_core.formcheck import (
    ConfirmResult,
    FileFieldsResult,
    FormResult,
    PlanResult,
)
from nanoapp_core.runcontrol import Described, LeftBehind, Request
from nanoapp_core.runsnapshot import RunSnapshot
from nanoapp_core.runqueue import QueueEntry, QueueView, RunQueue
from nanoapp_core.plugins import ExperimentSpec, ParamSpec, RoleSpec
from nanoapp_core.problems import sentence
from nanoapp_sdk.problem import Problem

STARTED = time.mktime(datetime(2026, 5, 21, 14, 2, 13).timetuple())
REF = "fet-sweeps:fet_sweeps:transfer_curve"
RESISTANCE = "resistance-time:resistance:resistance"
LOCKIN = "lockin-sweep:lockin_sweep:lockin_sweep"
PULSES = "gate-pulses:gate_pulses:gate_pulses"
RUN = "r12"
FORM_REF = "plug:mod:exp"  # the ref of `make_offer()`
TOTAL = 81
FOLDER = Path(
    "/data/Anna/Transfer curves/2026-05-21_140213_transfer-curve_S12_vds=0.1V"
)
VALUES: dict[str, object] = {
    "vds": 0.1,
    "settle": 0.02,
    "vg_start": -20.0,
    "vg_stop": 20.0,
    "step": 0.5,
    "sweep_back": True,
    "cycles": 1,
}
COLUMNS = {"vg": "V", "vds": "V", "ids": "A", "ig": "A"}
NAMES = {
    "vg": "V_g",
    "vds": "V_ds",
    "ids": "i_ds",
    "ig": "i_g",
}  # as the FET plugins label them
UNSAFE = "smu1 did not answer while gate was at 3.000 V"
RAISED = "The experiment stopped: division by zero"
UNSAVED = "The data could not be saved: no space left on the disk. The points up to then are kept."


def parameters(vds: float = 0.1) -> tuple[dict[str, Any], ...]:
    """The transfer curve's parameters, as `plugins/fet-sweeps/fet_sweeps.py` declares them, under the same
    headings (`vds` default as asked; `sweep_back` on, so the pictures draw the way back)."""
    drain = {"en": "Drain", "it": "Drain"}
    sweep = {"en": "Gate sweep", "it": "Sweep del gate"}
    direction = {"en": "Direction", "it": "Direzione"}
    timing = {"en": "Timing", "it": "Tempi"}
    return (
        {"name": "vds", "label": {"en": "Drain voltage Vds", "it": "Tensione di drain Vds"},
         "type": "float", "unit": "V", "default": vds, "min": -1.0, "max": 1.0, "heading": drain},
        {"name": "vg_start", "label": {"en": "Gate from", "it": "Gate da"},
         "type": "float", "unit": "V", "default": -20.0, "heading": sweep},
        {"name": "vg_stop", "label": {"en": "Gate to", "it": "Gate a"},
         "type": "float", "unit": "V", "default": 20.0, "heading": sweep},
        {"name": "step", "label": {"en": "Gate step", "it": "Passo del gate"},
         "type": "float", "unit": "V", "default": 0.5, "min": 0.001, "heading": sweep},
        {"name": "sweep_back", "label": {"en": "Sweep back", "it": "Ritorno"},
         "type": "bool", "default": True, "heading": direction, "drawing": True,
         "help": {"en": "After the gate reaches its end, sweep it back to where it started.",
                  "it": "Dopo l'arrivo del gate, lo riporta al punto di partenza."}},
        {"name": "cycles", "label": {"en": "Cycles", "it": "Cicli"},
         "type": "int", "default": 1, "min": 1, "max": 50, "heading": direction, "drawing": True,
         "when": {"name": "sweep_back", "values": [True]},
         "help": {"en": "How many times the gate goes there and back.",
                  "it": "Quante volte il gate va e torna."}},
        {"name": "settle", "label": {"en": "Settling time", "it": "Tempo di assestamento"},
         "type": "float", "unit": "s", "default": 0.02, "min": 0.0, "heading": timing},
    )  # fmt: skip


def transfer_spec() -> ExperimentSpec:
    """The manifest spec of the transfer curve: its roles and parameters, and a `plan`."""
    return ExperimentSpec.from_data({
        "entry": "fet_sweeps:transfer_curve",
        "kind": "experiment",
        "name": {"en": "Transfer curve", "it": "Curva di trasferimento"},
        "roles": [
            {"name": "gate", "kind": "SourceMeter", "methods": ["set_voltage"]},
            {"name": "drain", "kind": "SourceMeter", "methods": ["set_voltage"]},
        ],
        "columns": [{"name": name, "unit": unit} for name, unit in COLUMNS.items()],
        "plan": True,
        "parameters": list(parameters()),
    })  # fmt: skip


def transfer_plan(request: Request) -> PlanResult:
    """What `plan_transfer` in fet-sweeps says: the gate's path, the drain's level, points and settling time."""
    values = request.values
    start, stop, step = (
        float(values[name]) for name in ("vg_start", "vg_stop", "step")
    )
    count = int(abs(stop - start) / step) + 1
    up = [start + (stop - start) * at / (count - 1) for at in range(count)]
    path = [*up]
    if values["sweep_back"]:
        path = [
            level
            for _ in range(int(values["cycles"]))
            for level in (*up, *reversed(up))
        ]
    points = len(path)
    return PlanResult(
        {"drain": (float(values["vds"]),), "gate": tuple(path)},
        {"drain": 1, "gate": points},
        points * (float(values["settle"]) + 0.41),
        points,
        drawings={"Direction": [{"levels": path, "dashed": False}]},
        request=request,
    )


def specs(tables: tuple[dict[str, Any], ...]) -> tuple[ParamSpec, ...]:
    """The parameters an offer holds, from the tables a manifest would."""
    return tuple(ParamSpec.from_data(table) for table in tables)


def transfer_offer(blockers: tuple[Problem, ...] = (), vds: float = 0.1) -> Offer:
    return Offer(
        ref=REF,
        name={"en": "Transfer curve", "it": "Curva di trasferimento"},
        plugin="fet-sweeps",
        version="0.3.1",
        folder=Path("/plugins/fet-sweeps"),
        roles=(("gate", "SourceMeter"), ("drain", "SourceMeter")),
        parameters=specs(parameters(vds)),
        columns=COLUMNS,
        plots=(("vg", "ids"), ("vg", "ig")),
        in_name=("vds",),
        blockers=blockers,
        column_labels={
            name: {"en": NAMES[name], "it": NAMES[name]} for name in COLUMNS
        },
    )


def resistance_offer() -> Offer:
    """Blocked: its `probe` has no channel."""
    return Offer(
        ref=RESISTANCE,
        name="Resistance over time",
        plugin="resistance-time",
        version="0.2.0",
        folder=Path("/plugins/resistance-time"),
        roles=(("probe", "SourceMeter"),),
        parameters=specs((
            {"name": "current", "label": "Current", "type": "float", "unit": "A",
             "default": 1e-6},
            {"name": "duration", "label": "Duration", "type": "float", "unit": "s",
             "default": 60.0, "min": 0.0},
        )),
        columns={"t": "s", "r": "ohm"},
        plots=(("t", "r"),),
        in_name=(),
        blockers=(Problem("missing-role", {"role": "probe", "kind": "SourceMeter"}),),
    )  # fmt: skip


def unreadable_offer() -> Offer:
    """A plugin the core could not read: its name three times, and the problem."""
    return Offer(
        "old-tools", "old-tools", "old-tools", "", Path("/plugins/old-tools"),
        (), (), {}, (), (), (),
        Problem("manifest", {"detail": 'line 14, expected "," or "}"'}),
    )  # fmt: skip


def lockin_spec() -> ExperimentSpec:
    """The manifest spec of a lock-in sweep, as the test plugin `lockin-sweep` declares it: one
    lock-in, a list of sources (use, value, start, stop, points with `when`), an optional meter,
    two parameter headings, and a layout the worker gives."""
    when_fixed = {"name": "use", "values": ["fixed"]}
    when_axis = {"name": "use", "values": ["inner", "outer"]}
    return ExperimentSpec.from_data(
        {
            "entry": "lockin_sweep:lockin_sweep",
            "kind": "experiment",
            "name": {"en": "Lock-in sweep", "it": "Sweep lock-in"},
            "roles": [
                {
                    "name": "lockin",
                    "kind": "LockIn",
                    "methods": ["read_xy"],
                    "label": {"en": "Lock-in", "it": "Lock-in"},
                },
                {
                    "name": "sources",
                    "kind": "DCSource",
                    "methods": ["set_level"],
                    "shape": "list",
                    "max": 6,
                    "label": {"en": "Sources", "it": "Sorgenti"},
                    "settings": [
                        {
                            "name": "use",
                            "type": "str",
                            "default": "fixed",
                            "choices": ["fixed", "inner", "outer"],
                            "choice_labels": {
                                "fixed": {"en": "Fixed", "it": "Fisso"},
                                "inner": {"en": "Inner", "it": "Interno"},
                                "outer": {"en": "Outer", "it": "Esterno"},
                            },
                            "label": {"en": "Use", "it": "Uso"},
                        },
                        {
                            "name": "value",
                            "type": "float",
                            "unit": "V",
                            "default": 0.0,
                            "label": {"en": "Value", "it": "Valore"},
                            "when": when_fixed,
                        },
                        {
                            "name": "start",
                            "type": "float",
                            "unit": "V",
                            "default": 0.0,
                            "label": {"en": "Start", "it": "Inizio"},
                            "when": when_axis,
                        },
                        {
                            "name": "stop",
                            "type": "float",
                            "unit": "V",
                            "default": 1.0,
                            "label": {"en": "Stop", "it": "Fine"},
                            "when": when_axis,
                        },
                        {
                            "name": "points",
                            "type": "int",
                            "default": 11,
                            "min": 2,
                            "max": 201,
                            "label": {"en": "Points", "it": "Punti"},
                            "when": when_axis,
                        },
                    ],
                },
                {
                    "name": "meter",
                    "kind": "Voltmeter",
                    "methods": ["read_voltage"],
                    "shape": "optional",
                    "label": {"en": "Meter", "it": "Voltmetro"},
                },
            ],
            "layout": True,
            "check": True,
            "confirm": True,
            "parameters": list(lockin_parameters()),
        }
    )


def lockin_parameters() -> tuple[dict[str, Any], ...]:
    """The lock-in sweep's parameters: Reference (open; the trigger level only for an external
    reference) and Timing (folded)."""
    return (
        {
            "name": "frequency",
            "type": "float",
            "unit": "Hz",
            "default": 137.0,
            "min": 0.001,
            "max": 102000.0,
            "heading": "Reference",
            "label": {"en": "Frequency", "it": "Frequenza"},
        },
        {
            "name": "harmonic",
            "type": "int",
            "default": 1,
            "min": 1,
            "max": 19999,
            "heading": "Reference",
            "label": {"en": "Harmonic", "it": "Armonica"},
        },
        {
            "name": "reference",
            "type": "str",
            "choices": ["internal", "external"],
            "choice_labels": {
                "internal": {"en": "Internal", "it": "Interno"},
                "external": {"en": "External", "it": "Esterno"},
            },
            "default": "internal",
            "heading": "Reference",
            "label": {"en": "Source", "it": "Sorgente"},
        },
        {
            "name": "amplitude",
            "type": "float",
            "unit": "V",
            "default": 0.1,
            "min": 0.004,
            "max": 5.0,
            "heading": "Reference",
            "when": {"name": "reference", "values": ["internal"]},
            "label": {"en": "Amplitude", "it": "Ampiezza"},
        },
        {
            "name": "trigger",
            "type": "float",
            "unit": "V",
            "default": 1.0,
            "heading": "Reference",
            "when": {"name": "reference", "values": ["external"]},
            "label": {"en": "Trigger level", "it": "Livello di trigger"},
        },
        {
            "name": "tau",
            "type": "float",
            "unit": "s",
            "default": 0.1,
            "min": 0.0,
            "heading": {"en": "Timing", "it": "Tempi"},
            "folded": True,
            "label": {"en": "Time constant", "it": "Costante di tempo"},
        },
        {
            "name": "wait",
            "type": "float",
            "unit": "s",
            "default": 0.0,
            "min": 0.0,
            "heading": {"en": "Timing", "it": "Tempi"},
            "folded": True,
            "label": {"en": "Wait at each point", "it": "Attesa a ogni punto"},
        },
    )


def lockin_layout() -> dict[str, Any]:
    """The layout a lock-in sweep's worker gives: the columns the run writes."""
    return {
        "columns": [
            {"name": "gate", "unit": "V"},
            {"name": "X", "unit": "V", "label": {"en": "X", "it": "X"}},
            {"name": "Y", "unit": "V"},
        ],
        "plots": [("gate", "X")],
    }


def lockin_offer(blockers: tuple[Problem, ...] = ()) -> Offer:
    """A lock-in sweep: a lock-in, a list of sources, an optional meter."""
    return Offer(
        ref=LOCKIN,
        name={"en": "Lock-in sweep", "it": "Sweep lock-in"},
        plugin="lockin-sweep",
        version="0.1.0",
        folder=Path("/plugins/lockin-sweep"),
        roles=(("lockin", "LockIn"), ("sources", "DCSource"), ("meter", "Voltmeter")),
        parameters=specs(lockin_parameters()),
        columns={"gate": "V", "X": "V", "Y": "V"},
        plots=(("gate", "X"),),
        in_name=(),
        blockers=blockers,
        kind_labels={"DCSource": "DC source"},
    )


REAL_LOCKIN = "lock-in:lock_in.form:LockinMeasurement"


def real_lockin_spec() -> ExperimentSpec:
    """The manifest spec of the real lock-in plugin: its generated declaration, read as it stands."""
    path = Path(__file__).parents[2] / "plugins" / "lock-in" / "pyproject.toml"
    declared = tomllib.loads(path.read_text(encoding="utf-8"))["tool"]["nanoapp"][
        "declared"
    ]
    return ExperimentSpec.from_data(declared[0])


def real_lockin_layout() -> dict[str, Any]:
    """What `lock_in.layout` gives, in short: the frequency, the four readings and a plot."""
    return {
        "columns": [
            {"name": "frequency", "unit": "Hz"},
            {"name": "X", "unit": "V"},
            {"name": "Y", "unit": "V"},
            {"name": "R", "unit": "V"},
            {"name": "phase", "unit": "deg", "label": {"en": "θ", "it": "θ"}},
        ],
        "plots": [("frequency", "X"), ("frequency", "R")],
    }


def real_lockin_plan(request: Request) -> PlanResult:
    """What `lock_in.summary` says of the default run: a frequency sweep on the reference, as a few levels."""
    values = request.values
    points = int(values.get("freq_points", 21))
    start, stop = (
        float(values.get("freq_start", 10.0)),
        float(values.get("freq_stop", 1000.0)),
    )
    levels = tuple(start + (stop - start) * at / (points - 1) for at in range(points))
    return PlanResult(
        {"frequency": levels},
        {"frequency": points},
        points * 1.6,
        points,
        request=request,
    )


def real_kind_labels() -> dict[str, Any]:
    """What the shipped drivers call their kinds, as core reads them for an offer."""
    folders = sorted(
        p for p in (Path(__file__).parents[2] / "plugins").iterdir() if p.is_dir()
    )
    return driver_kind_labels(plugins.find(folders))


def real_lockin_offer(blockers: tuple[Problem, ...] = ()) -> Offer:
    """The real lock-in experiment as the core offers it, its roles read from the declaration."""
    spec = real_lockin_spec()
    return Offer(
        ref=REAL_LOCKIN,
        name={"en": "Lock-in measurement", "it": "Misura lock-in"},
        plugin="lock-in",
        version="0.1.0",
        folder=Path("/plugins/lock-in"),
        roles=tuple((r.name, r.kind) for r in spec.roles),
        parameters=spec.parameters,
        columns={"frequency": "Hz", "X": "V", "Y": "V", "R": "V", "phase": "deg"},
        plots=(("frequency", "X"), ("frequency", "R")),
        in_name=(),
        blockers=blockers,
        kind_labels=real_kind_labels(),
    )


PULSES_TEXT = b"-20\n-10\n0\n10\n20\n"
PULSES_LINES = (
    {"en": "Applies 412 gate values from gate-pulses.csv",
     "it": "Applica 412 valori di gate da gate-pulses.csv"},
    {"en": "Takes about 3 min", "it": "Dura circa 3 min"},
    {"en": "Gate and drain outputs will be on",
     "it": "Le uscite gate e drain saranno accese"},
)  # fmt: skip


def pulses_parameters() -> tuple[dict[str, Any], ...]:
    """The gate pulses' parameters: a file of values to apply, and the wait after each."""
    return (
        {"name": "table", "type": "file", "suffixes": [".csv"], "max_kb": 64,
         "label": {"en": "Gate values", "it": "Valori di gate"}},
        {"name": "wait", "type": "float", "unit": "s", "default": 0.1, "min": 0.0,
         "label": {"en": "Wait after each", "it": "Attesa dopo ciascuno"}},
    )  # fmt: skip


def pulses_spec() -> ExperimentSpec:
    """The manifest spec of the gate pulses: a file parameter, a check, and a `confirm`."""
    return ExperimentSpec.from_data({
        "entry": "gate_pulses:gate_pulses",
        "kind": "experiment",
        "name": {"en": "Gate pulses", "it": "Impulsi di gate"},
        "roles": [],
        "layout": True,
        "check": True,
        "confirm": True,
        "parameters": list(pulses_parameters()),
    })  # fmt: skip


def pulses_offer() -> Offer:
    """Gate pulses from a file: one file parameter, and a summary to confirm."""
    return Offer(
        ref=PULSES,
        name={"en": "Gate pulses", "it": "Impulsi di gate"},
        plugin="gate-pulses",
        version="0.1.0",
        folder=Path("/plugins/gate-pulses"),
        roles=(),
        parameters=specs(pulses_parameters()),
        columns={"gate": "V", "ids": "A"},
        plots=(("gate", "ids"),),
        in_name=(),
        blockers=(),
    )


def read_file_fields(request: Request, file: str, new: bool) -> FileFieldsResult:
    """A CSV-only from_file hook: a .csv gives its columns and delimiter, a .parquet its column only."""
    name = request.values[file]["name"]
    if name.endswith(".parquet"):
        fields = {"column": {"choices": ["vg"], "value": "vg", "shown": True},
                  "delimiter": {"choices": None, "value": None, "shown": False}}  # fmt: skip
    else:
        fields = {"column": {"choices": ["vg", "id"], "value": "vg" if new else None, "shown": True},
                  "delimiter": {"choices": None, "value": ";" if new else None, "shown": True}}  # fmt: skip
    note = {"en": f"Read {name}", "it": f"Letto {name}"}
    return FileFieldsResult(fields, request=request, notes={"table": note})


def from_file_offer() -> Offer:
    """Pulses read from a file: the file, its column and delimiter filled in from it."""
    offer = pulses_offer()
    file = {"from_file": "table", "heading": "Pulse file"}
    more = (
        {"name": "table", "type": "file", "suffixes": [".csv", ".parquet"], "max_kb": 64,
         "label": "Pulse file", **file},
        {"name": "column", "type": "str", "default": "", "label": "Column", **file},
        {"name": "delimiter", "type": "str", "default": ",", "label": "Delimiter", **file},
    )  # fmt: skip
    return replace(offer, parameters=specs(more))


REAL_PULSES = "pulses:pulses.form:pulses"
# The file the pulses pictures choose: a header row, semicolons and decimal commas, 40 alternating levels.
PULSE_LEVELS = tuple(0.0 if n % 2 == 0 else 5.0 for n in range(40))
PULSE_CSV = (
    "Vg;Vds\n" + "".join(f"{v:g};0,1\n".replace(".", ",") for v in PULSE_LEVELS)
).encode()
PULSE_WORDS = {
    "en": "Read as a CSV: semicolons, decimal commas, a header row. Column Vg (1 of 2), 40 values, 0 to 5 V; first: 0, 5, 0, 5, 0, 5, …",
    "it": "Letto come CSV: punti e virgola, virgole decimali, una riga di intestazione. Colonna Vg (1 di 2), 40 valori, da 0 a 5 V; primi: 0, 5, 0, 5, 0, 5, …",
}
PULSE_SWITCH = {
    "en": "Stop a run if this output switches off: on for the gate, off for the drain (set on the Instruments page)",
    "it": "Ferma la misura se questa uscita si spegne: attivo per il gate, non attivo per il drain (si imposta nella pagina Strumenti)",
}
# What the real `pulses.summary.confirm` gives for this file and two Keithley 2612 channels (G2, G4).
REAL_PULSES_LINES = (
    PULSE_WORDS,
    {"en": "V_g follows pulses.csv, column Vg: 40 values, 0 to 5 V, ramped edges",
     "it": "V_g segue pulses.csv, colonna Vg: 40 valori, da 0 a 5 V, salti a rampa"},
    {"en": "V_ds: 0.1 V", "it": "V_ds: 0.1 V"},
    {"en": "Wait after a change: 0.4 s", "it": "Attesa dopo una modifica: 0.4 s"},
    {"en": "40 points · about 16 s (wait 0.4 s after each value, plus walks and readings)",
     "it": "40 punti · circa 16 s (attesa di 0.4 s dopo ogni valore, più rampe e letture)"},
    {"en": "Gate: smu1 · a — back gate (Keithley 2612), current limit 1 µA",
     "it": "Gate: smu1 · a — back gate (Keithley 2612), limite di corrente 1 µA"},
    {"en": "Drain: smu1 · b — drain (Keithley 2612), current limit 1 µA",
     "it": "Drain: smu1 · b — drain (Keithley 2612), limite di corrente 1 µA"},
    PULSE_SWITCH,
    {"en": "Both outputs are switched on, and walked to 0 V at the end, on Stop and on an error",
     "it": "Entrambe le uscite vengono accese e riportate a 0 V alla fine, con Stop e in caso di errore"},
)  # fmt: skip


def real_pulses_spec() -> ExperimentSpec:
    """The manifest spec of the real pulses plugin: its generated declaration, read as it stands."""
    path = Path(__file__).parents[2] / "plugins" / "pulses" / "pyproject.toml"
    declared = tomllib.loads(path.read_text(encoding="utf-8"))["tool"]["nanoapp"][
        "declared"
    ]
    return ExperimentSpec.from_data(declared[0])


def real_pulses_layout() -> dict[str, Any]:
    """What `pulses.plots.layout` gives: the ten columns and the four plots."""
    columns = [
        ("point", "", {"en": "Point", "it": "Punto"}),
        ("repeat", "", {"en": "Repeat", "it": "Ripetizione"}),
        ("row", "", {"en": "Row", "it": "Riga"}),
        ("vg", "V", "V_g"),
        ("vds", "V", "V_ds"),
        ("vg_read", "V", {"en": "V_g read", "it": "V_g letta"}),
        ("vds_read", "V", {"en": "V_ds read", "it": "V_ds letta"}),
        ("ids", "A", "i_ds"),
        ("ig", "A", "i_g"),
        ("t_set", "s", {"en": "Level set at", "it": "Livello impostato a"}),
    ]
    pair = {"en": "V_g and i_ds", "it": "V_g e i_ds"}
    timed = {"en": "V_g and i_ds, time", "it": "V_g e i_ds, tempo"}
    return {
        "columns": [{"name": n, "unit": u, "label": label} for n, u, label in columns],
        "plots": [
            {"x": "point", "y": "vg", "by": "repeat", "y2": "ids", "last": 300,
             "title": pair, "style": "both", "lines": [{"y": 0}]},
            {"x": "point", "y": "ig", "by": "repeat", "last": 300, "title": "i_g"},
            {"x": "t_set", "y": "vg", "by": "repeat", "y2": "ids", "last": 300,
             "title": timed, "style": "both"},
            {"x": "t_set", "y": "ig", "by": "repeat", "last": 300,
             "title": {"en": "i_g, time", "it": "i_g, tempo"}},
        ],
    }  # fmt: skip


def real_pulses_offer(blockers: tuple[Problem, ...] = ()) -> Offer:
    """The real pulses experiment as the core offers it: roles and fields read from its declaration."""
    spec = real_pulses_spec()
    return Offer(
        ref=REAL_PULSES,
        name={"en": "Pulses", "it": "Impulsi"},
        plugin="pulses",
        version="0.3.1",
        folder=Path("/plugins/pulses"),
        roles=tuple((r.name, r.kind) for r in spec.roles),
        parameters=spec.parameters,
        columns={"vg": "V", "vds": "V", "ids": "A", "ig": "A"},
        plots=(),
        in_name=(),
        blockers=blockers,
        kind_labels=real_kind_labels(),
    )


def real_pulses_fields(request: Request, file: str, new: bool) -> FileFieldsResult:
    """What the pulses `file_fields` hook answers for the chosen CSV: its fields and the note."""
    fields = {
        "column": {"choices": ["Vg", "Vds"], "value": "Vg" if new else None, "shown": True},
        "header": {"choices": None, "value": True if new else None, "shown": True},
        "delimiter": {"choices": None, "value": "semicolon" if new else None, "shown": True},
        "decimal": {"choices": None, "value": "," if new else None, "shown": True},
    }  # fmt: skip
    return FileFieldsResult(fields, request=request, notes={"file": PULSE_WORDS})


def real_pulses_plan(request: Request, running: Request | None = None) -> PlanResult:
    """The levels of the file and its drawing, as `pulses.summary.plan` gives them."""
    count = len(PULSE_LEVELS)
    drawing = [{"levels": list(PULSE_LEVELS), "dashed": False}]
    # a form locked while measuring keeps its values: the run's own say whether the drain is swept
    swept = (running or request).values.get("other_use") == "swept"
    drains = (0.1, 0.2, 0.3) if swept else (0.1,)
    return PlanResult(
        {
            "gate": PULSE_LEVELS * len(drains),
            "drain": tuple(v for v in drains for _ in PULSE_LEVELS),
        },
        {"gate": count * len(drains), "drain": count * len(drains)},
        16.0 * len(drains),
        count * len(drains),
        count,
        drawings={"Pulse file": drawing, "File degli impulsi": drawing},
        request=request,
    )


def real_pulses_points(count: int) -> tuple[dict[str, float], ...]:
    """The first `count` points of a pulse run: 40 rows, the drain at 0.1, 0.2 and 0.3 V in turn."""
    rows = []
    for i in range(count):
        repeat, row = divmod(i, len(PULSE_LEVELS))
        vg = PULSE_LEVELS[row]
        vds = 0.1 * (repeat + 1)
        ids = (0.4 + 3.0 * vg / 5.0 * math.exp(-(row % 2) * 0.1)) * 1e-6 * (repeat + 1)
        rows.append({"point": i + 1, "repeat": repeat + 1, "row": row + 1, "vg": vg, "vds": vds,
                     "vg_read": vg, "vds_read": vds, "ids": ids, "ig": (30.0 + 2.0 * vg) * 1e-12,
                     "t_set": 0.9 * (i + 1)})  # fmt: skip
    return tuple(rows)


def real_pulses_live() -> Scene:
    """A pulse run, 61 of 120 points, the second drain value, as Live shows it."""
    count = 61
    blockers = (Problem("run-active", {"experiment": "Pulses"}),)
    request = Request(
        REAL_PULSES, {"pulsed": "gate", "other_use": "swept"}, "S12", "", ""
    )
    view = run_view(
        "running", points=count, done=count, total=120, elapsed=55.0, remaining=54.0,
        experiment=REAL_PULSES, title="Pulses", request=request, layout=real_pulses_layout(),
    )  # fmt: skip
    return Scene(
        (real_pulses_offer(blockers), transfer_offer(blockers)),
        view=view,
        points=real_pulses_points(count),
        log=log_of(count)[:2]
        + tuple(
            line(
                0.9 * (at + 1),
                f"Point {at + 1} of 120 · Vg {row['vg']:.0f} V · Ids {row['ids'] * 1e6:.1f} µA",
                source="experiment",
            )
            for at, row in enumerate(real_pulses_points(count))
            if at >= count - 2
        ),
        opened=REAL_PULSES,
        specs={REAL_PULSES: real_pulses_spec()},
    )


def real_pulses_form(**more: Any) -> Scene:
    """The pulses page, ready for a file to be chosen (the picture's step does it)."""
    return Scene(
        (real_pulses_offer(), transfer_offer()),
        opened=REAL_PULSES,
        specs={REAL_PULSES: real_pulses_spec()},
        layout=real_pulses_layout(),
        file_hook=real_pulses_fields,
        **more,
    )


FORM_PARAMETERS = (
    {
        "name": "vds",
        "type": "float",
        "unit": "V",
        "default": 0.1,
        "min": -1.0,
        "max": 1.0,
    },
    {"name": "n", "type": "int", "default": 3},
    {"name": "mode", "type": "str", "choices": ["a", "b"], "default": "a"},
    {"name": "fast", "type": "bool", "default": False},
    {"name": "tag", "type": "str", "default": ""},
)


def plan_spec(entry: str = "mod:exp") -> ExperimentSpec:
    """The manifest spec of `make_offer`'s experiment when it declares a `plan`."""
    return ExperimentSpec.from_data({
        "entry": entry,
        "kind": "experiment",
        "name": "Transfer curve",
        "roles": [
            {"name": "gate", "kind": "SourceMeter", "methods": ["set_voltage"]},
            {"name": "drain", "kind": "SourceMeter", "methods": ["set_voltage"]},
        ],
        "columns": [{"name": "vg", "unit": "V"}, {"name": "ids", "unit": "A"}],
        "plan": True,
        "parameters": list(FORM_PARAMETERS),
    })  # fmt: skip


def make_offer(
    name: str = "Transfer curve",
    plugin: str = "plug",
    entry: str = "mod:exp",
    blockers: tuple = (),
    problem: Problem | None = None,
    parameters: tuple = FORM_PARAMETERS,
    **more: Any,
) -> Offer:
    fields: dict[str, Any] = {
        "ref": f"{plugin}:{entry}",
        "name": name,
        "plugin": plugin,
        "version": "1.0",
        "folder": Path("/plugins") / plugin,
        "roles": (("gate", "SourceMeter"), ("drain", "SourceMeter")),
        "parameters": specs(parameters),
        "columns": {"vg": "V", "ids": "A"},
        "plots": (["vg", "ids"],),
        "in_name": ("vds",),
        "blockers": blockers,
        "problem": problem,
    }
    fields.update(more)
    return Offer(**fields)


def curve(count: int) -> tuple[dict[str, float], ...]:
    """The first `count` points of the mockups' sweep: Vg from -20 V by 0.5 V, 81 of them."""
    rows = []
    for i in range(count):
        vg = -20.0 + 0.5 * i
        ids = (0.3 + 26.0 / (1.0 + math.exp((vg + 6.0) / 8.0))) * 1e-6
        rows.append({"vg": vg, "vds": 0.1, "ids": ids, "ig": (12.0 + 0.2 * vg) * 1e-12})
    return tuple(rows)


def _clock(seconds: float) -> str:
    return time.strftime("%H:%M:%S", time.localtime(STARTED + seconds))


def line(seconds: float, text: str, level: str = "info", source: str = "core") -> dict:
    return {"time": _clock(seconds), "level": level, "source": source, "text": text}


def point_lines(count: int) -> list[dict[str, str]]:
    """The log lines of the last two points of a run that has `count`."""
    rows = curve(count)
    found = []
    for i in range(max(count - 2, 0), count):
        row = rows[i]
        text = f"Point {i + 1} of {TOTAL} · Vg {row['vg']:.1f} V · Ids {row['ids'] * 1e6:.1f} µA"
        found.append(line(0.8 * (i + 1), text, source="experiment"))
    return found


def log_of(count: int, *after: dict) -> tuple[dict[str, str], ...]:
    head = [line(0, "State: starting"), line(0.5, "State: running")]
    return tuple(head + point_lines(count) + list(after))


def make_view(**changes: Any) -> RunSnapshot:
    return RunSnapshot(**changes)


def run_view(state: str = "running", **changes: Any) -> RunSnapshot:
    """The transfer curve of the mockups: run S12, 47 of 81 points after 38 s, 26 s to go."""
    base: dict[str, Any] = {
        "state": state,
        "run": RUN,
        "experiment": REF,
        "title": "Transfer curve",
        "request": Request(REF, dict(VALUES), "S12", "", ""),
        "folder": FOLDER,
        "points": 47,
        "done": 47,
        "total": TOTAL,
        "started": STARTED,
        "elapsed": 38.0,
        "remaining": 26.0,
        "safe": None,
        "not_safe": (),
        "error": None,
        "error_detail": None,
        "no_limits": (),
        "simulated": True,
        "exported": (),
        "export_problems": (),
        "awake": None,
        "busy": True,
    }
    base.update(changes)
    return RunSnapshot(**base)


def exports() -> tuple[Path, ...]:
    return (FOLDER / "transfer-curve.csv", FOLDER / "ids-against-vg.png")


def entries(*values: float, first: int = 1) -> tuple[QueueEntry, ...]:
    """Entries that differ in `vds`, as the mockup's queue (0.2 V, 0.5 V, 1 V)."""
    return tuple(
        QueueEntry(
            id=i,
            request=Request(REF, {**VALUES, "vds": value}, f"S{12 + i}", "", ""),
            title="Transfer curve",
            differs=(("vds", value, "V"),),
        )
        for i, value in enumerate(values, start=first)
    )


def make_entry(
    entry_id: int, vds: object = 0.1, ref: str = FORM_REF, **more: Any
) -> QueueEntry:
    """An entry as the core builds it: one parameter differs."""
    fields: dict[str, Any] = {
        "id": entry_id,
        "request": Request(ref, {"vds": vds}, f"run {entry_id}", "S", ""),
        "title": "Transfer curve",
        "differs": (("vds", vds, "V"),),
    }
    fields.update(more)
    return QueueEntry(**fields)


def make_hold(entry_id: int) -> QueueEntry:
    """A hold point (`Hold here`) among the entries."""
    return QueueEntry(entry_id, None, "", (), "hold")


def make_queue_view(**changes: Any) -> QueueView:
    base: dict[str, Any] = {
        "entries": (),
        "on": False,
        "position": None,
        "total": None,
        "held": None,
        "hold_after": False,
    }
    base.update(changes)
    # always the runs among the entries: a caller may pass back a view's old `waiting`
    base["waiting"] = sum(1 for e in base["entries"] if e.kind == "run")
    return QueueView(**base)


@dataclass(frozen=True)
class Scene:
    """One state: what the control offers and shows, what the queue shows, the points and log
    lines the control tells the window, the `tools.fakes.instruments` state that goes with it and the
    experiment (`opened`, a ref or "") a screen test opens to see its page."""

    offers: tuple[Offer, ...]
    view: RunSnapshot = field(default_factory=make_view)
    points: tuple[dict[str, float], ...] = ()
    log: tuple[dict[str, str], ...] = ()
    queue: QueueView = field(default_factory=make_queue_view)
    instruments: str = "ready"
    opened: str = ""
    leaving: str = (
        ""  # what `Run.leaving` says after `Seams.drive`: asking, stopping, stuck
    )
    specs: Mapping[str, ExperimentSpec] = field(default_factory=dict)
    layout: Mapping[str, Any] | None = (
        None  # what the worker's `form` gives, when asked
    )
    confirm: tuple = ()  # the lines the plugin's `confirm` gives (`StillControl.confirm`)
    file: Mapping[str, Any] | None = None  # a file in the form, changed on disk
    file_hook: Callable[[Request, str, bool], FileFieldsResult] | None = (
        None  # a from_file answer
    )
    wont_end: bool = False  # the run's program does not end unless `abandon` is forced


def _listed(transfer: Offer, running: tuple[Problem, ...] = ()) -> tuple[Offer, ...]:
    """The offers; `running` (a run going) goes first among the others' blockers, as the core says it."""
    other = resistance_offer()
    other = replace(other, blockers=(*running, *other.blockers))
    return (transfer, other, unreadable_offer())


def _form(blockers: tuple[Problem, ...] = (), vds: float = 0.1, **more: Any) -> Scene:
    return Scene(_listed(transfer_offer(blockers, vds)), opened=REF, **more)


def _going(state: str = "running", count: int = 47, **more: Any) -> Scene:
    """A run on the transfer curve (`state`, `count` points); the core says run-active meanwhile."""
    changes = more.pop("view", {})
    blockers = (Problem("run-active", {"experiment": "Transfer curve"}),)
    view = run_view(state, points=count, **changes)
    return Scene(
        _listed(transfer_offer(blockers), blockers),
        view=view,
        points=curve(count),
        log=more.pop("log", log_of(count)),
        opened=REF,
        **more,
    )


def _ended(
    state: str,
    count: int,
    *after: dict,
    blockers: tuple[Problem, ...] = (),
    instruments: str = "ready",
    **changes: Any,
) -> Scene:
    base: dict[str, Any] = {
        "busy": False,
        "remaining": None,
        "safe": True,
        "exported": exports(),
    }
    view = run_view(state, points=count, **{**base, **changes})
    return Scene(
        _listed(transfer_offer(blockers)),
        view=view,
        points=curve(count),
        log=log_of(count, *after),
        instruments=instruments,
        opened=REF,
    )


def _done() -> Scene:
    return _ended(
        "done", TOTAL, line(63.5, "Outputs brought to zero: gate 0.000 V, drain 0.000 V"),
        line(64, "State: done"),
        done=TOTAL, elapsed=64.0,
    )  # fmt: skip


def _done_kept() -> Scene:
    """A run that ended with its gate left on (F8): the result line says where."""
    return _ended(
        "done", TOTAL, line(63.5, "Gate kept on at 1.200 V"), line(64, "State: done"),
        done=TOTAL, elapsed=64.0, kept=(("gate", "smu1:a", 1.2, "V"),),
    )  # fmt: skip


def _stopped() -> Scene:
    return _ended(
        "stopped", 47, line(38.5, "Stopped by the person"), line(39, "State: stopped"),
        elapsed=39.0,
    )  # fmt: skip


def _raised(**changes: Any) -> Scene:
    detail = {"type": "ZeroDivisionError", "message": "division by zero",
              "file": "fet_sweeps.py", "line": 12}  # fmt: skip
    return _ended(
        "failed", 47, line(38.5, RAISED, "error", "experiment"), line(39, "State: failed"),
        error=RAISED, error_detail=detail, elapsed=39.0, **changes,
    )  # fmt: skip


def _failed() -> Scene:
    return _raised()


def _lost() -> Scene:
    """smu2 stopped answering during the run; the outputs were made safe."""
    error = "smu2 stopped answering: nothing answers at SIM::7"
    blockers = (
        Problem("not-connected", {"role": "drain", "instrument": "smu2"}),
        Problem("no-limits", {"role": "gate"}),
    )
    return _ended(
        "failed", 46, line(38, error, "error"), line(39, "State: failed"),
        error=error, elapsed=39.0, blockers=blockers, instruments="attention",
        error_detail={"type": "InstrumentLost", "message": error},
    )  # fmt: skip


def _notsafe() -> Scene:
    error = "smu1 stopped answering"
    return _ended(
        "failed", 46,
        line(38, "smu1: no answer after 3 tries (set gate to 3.000 V)", "error"),
        line(39, f"NOT safe: {UNSAFE}", "error"), line(39, "State: failed"),
        error=error, safe=False, not_safe=(UNSAFE,), elapsed=39.0,
        error_detail={"type": "InstrumentLost", "message": error},
        blockers=(Problem("not-safe", {"role": "gate", "channel": "smu1:a"}),), instruments="notsafe",
    )  # fmt: skip


def _nosave() -> Scene:
    detail = {"type": "RecordError", "message": UNSAVED}
    return _ended(
        "failed", 47, line(38.5, UNSAVED, "error"), line(39, "State: failed"),
        error=UNSAVED, error_detail=detail, elapsed=39.0, exported=(),
    )  # fmt: skip


def _awake() -> Scene:
    sentence = "The PC could not be kept awake: no permission to hold it"
    return _going(view={"awake": sentence})


def _queued(scene: Scene, **view: Any) -> Scene:
    """`scene` with three entries waiting (vds 0.2 V, 0.5 V, 1 V) and the queue on: run 2 of 5."""
    changes: dict[str, Any] = {
        "entries": entries(0.2, 0.5, 1.0),
        "on": True,
        "position": 2,
        "total": 5,
    }
    changes.update(view)
    return replace(scene, queue=make_queue_view(**changes))


TRANSFER_LINES = (
    {"en": "Drain 0.2 V, gate swept from -1 V to 2 V", "it": "Drain 0,2 V, gate da -1 V a 2 V"},
    {"en": "81 points, about 1 min", "it": "81 punti, circa 1 min"},
    {"en": "Gate and drain outputs will be on", "it": "Le uscite gate e drain saranno accese"},
)  # fmt: skip
TRANSFER_LINES_SECOND = (
    {"en": "Drain 0.5 V, gate swept from -1 V to 2 V", "it": "Drain 0,5 V, gate da -1 V a 2 V"},
    {"en": "81 points, about 1 min", "it": "81 punti, circa 1 min"},
    {"en": "Gate and drain outputs will be on", "it": "Le uscite gate e drain saranno accese"},
)  # fmt: skip
TRANSFER_LINES_LONG = (
    {"en": "Drain 1 V, gate swept from -1 V to 2 V", "it": "Drain 1 V, gate da -1 V a 2 V"},
    {"en": "Takes about 2 min", "it": "Dura circa 2 min"},
)  # fmt: skip


def _confirmed() -> Scene:
    """Waiting runs with the summary each was added with (Q4): a series of two, each value confirmed on its own, then a third run."""
    first, second, third = entries(0.2, 0.5, 1.0)
    return replace(
        Scene(_listed(transfer_offer()), opened=REF),
        queue=make_queue_view(entries=(
            replace(first, confirmation=TRANSFER_LINES),
            replace(second, confirmation=TRANSFER_LINES_SECOND),
            replace(third, confirmation=TRANSFER_LINES_LONG),
        )),
    )  # fmt: skip


def _held(scene: Scene, held: Problem, **view: Any) -> Scene:
    return _queued(scene, held=held, **view)


def _refused_at_turn() -> Scene:
    block = Problem("output-not-zero", {"role": "gate", "value": 2.0})
    ended = _ended(
        "done", TOTAL, done=TOTAL, elapsed=64.0, blockers=(block,), instruments="away"
    )
    return _held(
        ended, Problem("held-refused", {"blockers": [block.to_json()], "problems": {}})
    )


OUTPUT = "fet-sweeps:fet_sweeps:output_curve"
OUTPUT_GATES = (-10.0, -5.0, 0.0, 5.0, 10.0)
OUTPUT_SWEEP = 41  # the drain from 0 V to 4 V by 0.1 V, once for each gate value
OUTPUT_TOTAL = OUTPUT_SWEEP * len(OUTPUT_GATES)
OUTPUT_VALUES: dict[str, object] = {"vds_stop": 4.0, "vds_step": 0.1}


def output_offer(blockers: tuple[Problem, ...] = ()) -> Offer:
    """An experiment that draws a family (Ids against Vds, a curve for each value of Vg: `by`) and one curve."""
    names = {name: NAMES[name] for name in ("vds", "vg", "ids")}
    return Offer(
        ref=OUTPUT,
        name={"en": "Output characteristic", "it": "Caratteristica di uscita"},
        plugin="fet-sweeps",
        version="0.1.0",
        folder=Path("/plugins/fet-sweeps"),
        roles=(("gate", "SourceMeter"), ("drain", "SourceMeter")),
        parameters=specs((
            {"name": "vds_stop", "label": {"en": "Drain to", "it": "Drain a"},
             "type": "float", "unit": "V", "default": 4.0},
            {"name": "vds_step", "label": {"en": "Drain step", "it": "Passo del drain"},
             "type": "float", "unit": "V", "default": 0.1, "min": 0.001},
        )),
        columns={"vds": "V", "vg": "V", "ids": "A"},
        plots=({"x": "vds", "y": "ids", "by": "vg"}, ("vg", "ids")),
        in_name=(),
        blockers=blockers,
        column_labels={name: {"en": text, "it": text} for name, text in names.items()},
    )  # fmt: skip


def output_curve(count: int) -> tuple[dict[str, float], ...]:
    """The first `count` points of the output sweep: the drain from 0 V by 0.1 V at each gate value."""
    rows = []
    for i in range(count):
        gate, step = divmod(i, OUTPUT_SWEEP)
        vg, vds = OUTPUT_GATES[gate], 0.1 * step
        drive = (vg + 14.0) / 24.0
        rows.append({"vds": vds, "vg": vg,
                     "ids": 30e-6 * drive * math.tanh(vds / (0.8 + 2.4 * drive))})  # fmt: skip
    return tuple(rows)


def _family(count: int = 3 * OUTPUT_SWEEP + 7) -> Scene:
    """A run whose plot is a family: three curves done, the fourth under way."""
    blockers = (Problem("run-active", {"experiment": "Output characteristic"}),)
    rows = output_curve(count)
    last = rows[-1]
    view = run_view(
        "running",
        experiment=OUTPUT,
        title="Output characteristic",
        request=Request(OUTPUT, dict(OUTPUT_VALUES), "S12", "", ""),
        points=count,
        done=count,
        total=OUTPUT_TOTAL,
    )
    text = f"Point {count} of {OUTPUT_TOTAL} · Vg {last['vg']:.1f} V · Vds {last['vds']:.1f} V"
    return Scene(
        (output_offer(blockers), *_listed(transfer_offer())),
        view=view,
        points=rows,
        log=(line(0, "State: starting"), line(0.5, "State: running"),
             line(0.8 * count, text, source="experiment")),
        opened=OUTPUT,
    )  # fmt: skip


def _curves() -> Scene:
    """A finished transfer curve whose first plot draws Ids and Ig on a log axis, two curves."""
    scene = _done()
    plots = ({"x": "vg", "y": ["ids", "ig"], "log_y": True}, ("vg", "ids"))
    return replace(
        scene, offers=(replace(scene.offers[0], plots=plots), *scene.offers[1:])
    )


MAP_GATES = tuple(
    round(-1.5 + 0.1 * i, 1) for i in range(31)
)  # a map's columns, in volts
MAP_BIASES = tuple(round(0.05 * i, 2) for i in range(16))  # and its rows
MAP_TOTAL = len(MAP_GATES) * len(MAP_BIASES)


def lockin_map_offer(blockers: tuple[Problem, ...] = (), first: str = "R") -> Offer:
    """The lock-in sweep over gate and bias, drawing two maps on a declared grid: R (a
    positive magnitude, linear) and X (signed, around zero); `first` is the one the page shows."""
    maps = {
        "R": {"scale": "linear", "z": "R"},
        "X": {"scale": "symmetric", "z": "X"},
    }
    grid = {
        "map": True,
        "x": "gate",
        "y": "bias",
        "xs": list(MAP_GATES),
        "ys": list(MAP_BIASES),
    }
    order = (first, *(name for name in maps if name != first))
    return replace(
        lockin_offer(blockers),
        columns={"gate": "V", "bias": "V", "R": "V", "X": "V"},
        plots=tuple({**grid, **maps[name]} for name in order),
        column_labels={
            n: {"en": n.capitalize(), "it": n.capitalize()} for n in ("gate", "bias")
        },
    )


def map_curve(count: int) -> tuple[dict[str, float], ...]:
    """The first `count` points of the map sweep, serpentine: the gate goes up on the first bias,
    down on the next. R is a ridge of a few microvolts, X crosses zero along the gate."""
    rows = []
    for i in range(count):
        row, step = divmod(i, len(MAP_GATES))
        column = step if row % 2 == 0 else len(MAP_GATES) - 1 - step
        gate, bias = MAP_GATES[column], MAP_BIASES[row]
        ridge = math.exp(-((gate - 0.4 + 0.8 * bias) ** 2) / 0.35)
        r = (0.4 + 8.6 * ridge * (0.35 + 1.1 * bias)) * 1e-6
        x = r * math.sin(2.4 * gate + 2.0 * bias)
        rows.append({"gate": gate, "bias": bias, "R": r, "X": x})
    return tuple(rows)


def _mapped(first: str, count: int = 7 * len(MAP_GATES) + 14) -> Scene:
    """A lock-in sweep part way through its maps: seven rows done, the eighth half drawn."""
    blockers = (Problem("run-active", {"experiment": "Lock-in sweep"}),)
    rows = map_curve(count)
    last = rows[-1]
    view = run_view(
        "running",
        experiment=LOCKIN,
        title="Lock-in sweep",
        request=Request(
            LOCKIN, {"reference": "internal", "amplitude": 0.1}, "S12", "", ""
        ),
        points=count,
        done=count,
        total=MAP_TOTAL,
    )
    text = f"Point {count} of {MAP_TOTAL} · gate {last['gate']:.1f} V · bias {last['bias']:.2f} V"
    return Scene(
        (lockin_map_offer(blockers, first), resistance_offer()),
        view=view,
        points=rows,
        log=(line(0, "State: starting"), line(0.5, "State: running"),
             line(0.8 * count, text, source="experiment")),
        opened=LOCKIN,
        specs={LOCKIN: lockin_spec()},
        instruments="lockin-form",
    )  # fmt: skip


INPUTS = "lockin-sweep:lockin_sweep:inputs"


def inputs_offer() -> Offer:
    """A form holding each input M9.1 adds, beside a plain number and a choice, for the pictures."""
    tables = (
        {"name": "quantities", "type": "list[str]", "choices": ["X", "Y", "R", "theta"],
         "choice_labels": {"theta": "θ"}, "default": ["X", "Y"], "min": 1, "max": 3,
         "label": "Quantities"},
        {"name": "amplitude", "type": "float", "unit": "V", "default": 0.5, "min": 0.01,
         "max": 5.0, "slider": "linear", "label": "Amplitude"},
        {"name": "frequency", "type": "float", "unit": "Hz", "default": 137.0, "min": 1.0,
         "max": 100000.0, "slider": "log", "label": "Frequency"},
        {"name": "wait", "type": "float", "unit": "s", "default": 0.2, "min": 0.0, "max": 10.0,
         "step": 0.1, "label": "Wait"},
        {"name": "averages", "type": "int", "default": 4, "min": 1, "max": 100, "slider": "linear",
         "label": "Averages"},
        {"name": "autorange", "type": "bool", "default": True, "label": "Autorange"},
        {"name": "mode", "type": "str", "choices": ["a", "b"], "default": "a", "label": "Mode"},
    )  # fmt: skip
    return make_offer(
        "Inputs", "lockin-sweep", "lockin_sweep:inputs", parameters=tables
    )


def diode_offer() -> Offer:
    """The IV curve example as a first experiment names it, for the guide's picture of its form."""
    volts = {"type": "float", "unit": "V", "min": -100.0, "max": 100.0}
    values = (
        {"name": "start", **volts, "default": -1.0, "label": "Start voltage",
         "help": "Voltage of the first point."},
        {"name": "stop", **volts, "default": 0.9, "label": "Stop voltage",
         "help": "Voltage of the last point."},
        {"name": "points", "type": "int", "default": 39, "min": 2, "max": 10000, "label": "Points",
         "help": "How many voltages to measure, the first and the last included."},
    )  # fmt: skip
    return make_offer(
        "Diode test", "diode-test", "iv_curve:iv_curve", parameters=values,
        roles=(("smu", "SourceMeter"),), columns={"v": "V", "i": "A"}, plots=(["v", "i"],),
        in_name=(),
    )  # fmt: skip


STATES: dict[str, Callable[[], Scene]] = {
    "none": lambda: Scene(()),
    "list": lambda: Scene(_listed(transfer_offer())),
    "preparing": lambda: Scene(
        (transfer_offer((Problem("preparing", {"plugin": "fet-sweeps"}),)),)
    ),
    "form": lambda: _form(),
    "inputs-form": lambda: Scene((inputs_offer(), resistance_offer()), opened=INPUTS),
    "iv-form": lambda: Scene(
        (diode_offer(),), opened="diode-test:iv_curve:iv_curve", instruments="diode"
    ),
    "lockin-form": lambda: Scene(
        (lockin_offer(), resistance_offer()),
        opened=LOCKIN,
        specs={LOCKIN: lockin_spec()},
        layout=lockin_layout(),
        instruments="lockin-form",  # the lock-in, a list of two sources (one kept on) and the voltmeter its meter may take
    ),
    "lockin-real": lambda: Scene(
        (real_lockin_offer(), resistance_offer()),
        opened=REAL_LOCKIN,
        specs={REAL_LOCKIN: real_lockin_spec()},
        layout=real_lockin_layout(),
        instruments="lockin-wires",
    ),
    "confirm-form": lambda: Scene(
        (pulses_offer(), transfer_offer()),
        opened=PULSES,
        specs={PULSES: pulses_spec()},
        confirm=PULSES_LINES,
        file={"name": "gate-pulses.csv", "path": "/data/Anna/gate-pulses.csv"},
    ),
    "pulses-form": lambda: real_pulses_form(),
    "pulses-confirm": lambda: real_pulses_form(confirm=REAL_PULSES_LINES),
    "pulses-live": real_pulses_live,
    "from-file": lambda: Scene(
        (from_file_offer(),), opened=PULSES, file_hook=read_file_fields
    ),
    "form-wrong": lambda: _form(vds=2.0),
    "form-blocked": lambda: _form(
        (Problem("no-limits", {"role": "gate"}),), instruments="warning"
    ),
    "form-away": lambda: _form(
        (Problem("output-not-zero", {"role": "gate", "value": 2.0}),),
        instruments="away",
    ),
    "starting": lambda: _going(
        "starting",
        0,
        view={"done": None, "total": None, "elapsed": 0.0, "remaining": None},
        log=(line(0, "State: starting"),),
    ),
    "running": _going,
    "running-noprogress": lambda: _going(
        view={"done": None, "total": None, "remaining": None}
    ),
    "paused": lambda: _going("paused", log=log_of(47, line(38.5, "State: paused"))),
    "stopping": lambda: _going(
        "stopping", log=log_of(47, line(38.5, "State: stopping"))
    ),
    "making-safe": lambda: _going(
        "making safe", log=log_of(47, line(39, "State: making safe"))
    ),
    "done": _done,
    "done-kept": _done_kept,
    "family": _family,
    "curves": _curves,
    "map": lambda: _mapped("R"),
    "map-symmetric": lambda: _mapped("X"),
    "stopped": _stopped,
    "failed": _failed,
    "notsafe": _notsafe,
    "lost": _lost,
    "awake": _awake,
    "nosave": _nosave,
    "queue": lambda: _queued(_going()),
    "queue-confirm": _confirmed,
    "queue-idle": lambda: replace(
        Scene(_listed(transfer_offer()), opened=REF),
        queue=make_queue_view(entries=entries(0.2, 0.5, 1.0)),
    ),
    "queue-held-stopped": lambda: _held(_stopped(), Problem("held-stopped")),
    "queue-held-failed": lambda: _held(
        _failed(), Problem("held-failed", {"error": RAISED})
    ),
    "queue-held-refused": _refused_at_turn,
    "queue-held-notsafe": lambda: _held(
        _notsafe(), Problem("held-not-safe", {"names": [UNSAFE]})
    ),
    "queue-held-point": lambda: _held(  # the hold stays first, shown, until Continue
        _done(),
        Problem("held-point"),
        entries=(make_hold(10), *entries(0.2, 0.5, 1.0)),
        hold_after=True,
    ),
    "queue-holds": lambda: _queued(
        _going(),
        entries=(
            make_hold(10),
            *entries(0.2, 0.5),
            make_hold(11),
            *entries(1.0, first=3),
        ),
        hold_after=True,
    ),
    "leaving-run": lambda: replace(_going(), leaving="asking"),
    # the instruments hold a channel a run left (`tools.fakes.instruments`'s lists state): leaving brings it to zero
    "leaving-kept": lambda: replace(
        Scene(
            (lockin_offer(), resistance_offer()),
            opened=LOCKIN,
            specs={LOCKIN: lockin_spec()},
            layout=lockin_layout(),
            instruments="lists",
        ),
        leaving="asking",
    ),
    "leaving-queue": lambda: replace(
        Scene(
            _listed(transfer_offer()),
            queue=make_queue_view(entries=entries(0.2, 0.5, 1.0)),
            opened=REF,
        ),
        leaving="asking",
    ),
    "leaving-stopping": lambda: replace(_stopping(), leaving="stopping"),
    "leaving-stuck": lambda: replace(_stopping(), leaving="stuck", wont_end=True),
}


def _stopping() -> Scene:
    """A run asked to stop that has not ended (the way out of a project stops it)."""
    return _going("stopping", log=log_of(47, line(38.5, "State: stopping")))


def _flaw(field: str, problem: Problem) -> dict[str, Any]:
    """A field's problem as the core's form check gives it."""
    return {
        "field": field,
        "message": sentence(problem),
        "code": problem.code,
        "facts": dict(problem.facts),
    }


def _problem(spec: ParamSpec | None, value: object) -> Problem | None:
    """What the core says of a number typed in a field (a number's range) or of a multi-select's
    ticks (how many, by the core's own check); nothing else."""
    if spec is not None and spec.type.startswith("list["):
        return check_parameter_specs([spec], {spec.name: value})[1].get(spec.name)
    if spec is None or spec.type not in ("float", "int"):
        return None
    try:
        number = float(str(value).replace(",", "."))
    except ValueError:
        return Problem("not-a-number")
    if not math.isfinite(number):
        return Problem("not-a-number")
    unit = spec.unit or ""
    low, high = spec.min, spec.max
    if low is not None and number < low:
        return Problem("below-min", {"min": low, "unit": unit})
    if high is not None and number > high:
        return Problem("above-max", {"max": high, "unit": unit})
    return None


class FakeControl:
    """A `RunControl` that does what a test says. Calls land in `calls` as `(name, *args)`."""

    def __init__(self, live: Any, folders: Any, **kwargs: Any) -> None:
        self.live, self.folders, self.kwargs = live, folders, kwargs
        self.calls: list[tuple[Any, ...]] = []
        self.offer_list: list[Offer] = [make_offer()]
        self.problems: dict[str, Problem] = {}
        self.blockers: tuple[Problem, ...] = ()
        self.current = make_view()
        self.refuse: dict[str, Exception] = {}
        self.start_gate: threading.Event | None = None
        self.close_result = True
        self.close_gate: threading.Event | None = None
        self.closed = (
            False  # `begin_close` or `abandon` was called: like the core, no start
        )
        self.left = LeftBehind()
        self.order: list[str] = []
        self.threads: dict[str, str] = {}
        self.closed_with: list[float | None] = []
        self.ended_listeners: list[Callable[[Any], None]] = []
        self.free_listeners: list[Callable[[], None]] = []
        # the form's answer (step 6a): the manifest blocks `declared` gives, the plugin's own problems
        # (`{"field", "message"}`), its layout and error; `form_hook` replaces the whole answer
        self.specs: dict[str, ExperimentSpec] = {}
        self.plugin_problems: list[dict[str, Any]] = []
        self.layout: dict[str, Any] | None = None
        self.form_error: dict[str, Any] | None = None
        self.form_hook: Callable[[Request], FormResult] | None = None
        # confirm's answer (step 6e2): the lines it gives (text or per language), `confirm_hook`
        # replaces it, `confirm_gate` holds the answer back
        self.confirm_lines: tuple = ("Will apply 3 points",)
        self.confirm_hook: Callable[[Request], ConfirmResult] | None = None
        self.confirm_gate: threading.Event | None = None
        # plan's answer (M8.2 B): `plan_hook` makes it from the request (none: no levels),
        # `plan_gate` holds the answer back
        self.plan_hook: Callable[[Request], PlanResult] | None = None
        self.plan_gate: threading.Event | None = None
        # what a from_file hook answers: `file_hook(request, file, new)` -> FileFieldsResult
        self.file_hook: Callable[[Request, str, bool], FileFieldsResult] | None = None

    def _do(self, name: str, *args: Any) -> None:
        self.threads[name] = threading.current_thread().name
        self.calls.append((name, *args))
        if name in self.refuse:
            raise self.refuse[name]

    def called(self, name: str) -> list[tuple[Any, ...]]:
        return [call[1:] for call in self.calls if call[0] == name]

    def offers(self, picks: Any = None) -> list[Offer]:
        self._do("offers")
        return list(self.offer_list)

    def check(self, request: Request) -> tuple[Any, Any, Any]:
        self._do("check", request)
        return dict(request.values), dict(self.problems), tuple(self.blockers)

    def spec(self, ref: str) -> ExperimentSpec | None:
        return self.specs.get(ref)

    def problem(self, ref: str) -> None:
        return None

    def form(self, request: Request) -> FormResult:
        self._do("form", request)
        if self.form_hook is not None:
            return self.form_hook(request)
        core = [_flaw(name, problem) for name, problem in self.problems.items()]
        return FormResult(
            tuple(core) or tuple(self.plugin_problems),
            self.layout,
            self.form_error,
            request,
        )

    def confirm(self, request: Request) -> ConfirmResult:
        self._do("confirm", request)
        if self.confirm_gate is not None:
            assert self.confirm_gate.wait(30)
        if self.confirm_hook is not None:
            return self.confirm_hook(request)
        return ConfirmResult(tuple(self.confirm_lines), request=request)

    def plan(self, request: Request) -> PlanResult:
        self._do("plan", request)
        if self.plan_gate is not None:
            assert self.plan_gate.wait(30)
        if self.plan_hook is not None:
            return self.plan_hook(request)
        return PlanResult(request=request)

    def file_fields(
        self, request: Request, file: str, new: bool = False
    ) -> FileFieldsResult:
        self._do("file_fields", request, file, new)
        if self.file_hook is None:
            return FileFieldsResult(request=request)
        return self.file_hook(request, file, new)

    def folder_name(self, request: Request) -> str:
        self._do("folder_name", request)
        return f"run-{request.name or 'x'}"

    def start(self, request: Request) -> str:
        self._do("start", request)
        if self.closed:
            raise RunRefused("The run control closed.", (Problem("project-closing"),))
        if self.start_gate is not None:
            assert self.start_gate.wait(30)
        return "r1"

    def pause(self) -> None:
        self._do("pause")

    def resume(self) -> None:
        self._do("resume")

    def stop(self) -> bool:
        self._do("stop")
        self.order.append("control stop")
        return True

    def set_notes(self, folder: Path, notes: str) -> None:
        self._do("set_notes", folder, notes)
        if not self.current.busy or self.current.folder != folder:
            raise RunRefused("no run goes there")

    def follow(self, old: Path, new: Path) -> None:
        self._do("follow", old, new)

    def view(self) -> RunSnapshot:
        return self.current

    def begin_close(self) -> None:
        self._do("begin_close")
        self.closed = True
        self.order.append("control begin_close")

    def close(self, timeout: float | None = None) -> bool:
        self._do("close", timeout)
        self.closed = True  # `close` is `begin_close` and a wait
        self.closed_with.append(timeout)
        if self.close_gate is not None:
            self.close_gate.wait(30 if timeout is None else timeout)
        self.order.append("control closed")
        return self.close_result

    def abandon(self, reason: str = "", *, force: bool = False) -> bool:
        self._do("abandon", *((reason, "force") if force else (reason,)))
        self.closed = True
        self.order.append("control abandoned")
        # as the core's: the run it gave up is not busy before the answer is back
        self.current = replace(self.current, busy=False, state="failed")
        if "on_change" in self.kwargs:
            self.kwargs["on_change"]()
        return True

    def left_behind(self) -> LeftBehind:
        return self.left

    def on_ended(self, listener: Callable[[Any], None]) -> Callable[[], None]:
        """As the core's: `listener(result)` when a run ends; answers how to remove it."""
        self.ended_listeners.append(listener)
        return lambda: self.ended_listeners.remove(listener)

    def on_free(self, listener: Callable[[], None]) -> Callable[[], None]:
        """As the core's: `listener()` once a run's ending let the control go."""
        self.free_listeners.append(listener)
        return lambda: self.free_listeners.remove(listener)

    def end(self, result: Any) -> None:
        """A run ended: tell the listeners, then the free listeners, on the calling thread."""
        for listener in list(self.ended_listeners):
            listener(result)
        for listener in list(self.free_listeners):
            listener()

    def show(self, **changes: Any) -> None:
        """Make the view what `changes` say and tell the bridge, as the core does."""
        self.current = make_view(**changes)
        self.kwargs["on_change"]()


class StillControl(FakeControl):
    """A `RunControl` that shows one scene and does nothing when asked (its calls are recorded).

    Until `replay()` the control shows no run (idle): the bridges read the offers when a project opens
    and a run is drawn from them. `replay()` then tells the window what the scene holds, as the
    core's threads would: a change, the points in batches, then the log lines; call it once the
    offers are read.
    """

    def __init__(
        self,
        scene: Scene,
        live: Any = None,
        folders: Any = None,
        *,
        on_change: Callable[[], None] | None = None,
        on_points: Callable[[str | None, list], None] | None = None,
        on_log: Callable[[str | None, dict], None] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(live, folders, **kwargs)
        self.scene = scene
        self.on_change, self.on_points, self.on_log = on_change, on_points, on_log
        self.begun = False
        self.file_hook = scene.file_hook
        self.form_notes: dict[str, Any] | None = (
            None  # what the check says under fields
        )

    def _find(self, ref: str) -> Offer | None:
        return next((o for o in self.scene.offers if o.ref == ref), None)

    def offers(self, picks: Any = None) -> list[Offer]:
        self._do("offers")
        return list(self.scene.offers)

    def check(self, request: Request) -> tuple[dict, dict, tuple[Problem, ...]]:
        found = self._find(request.experiment)
        if found is None:
            return dict(request.values), {}, (Problem("unknown-experiment"),)
        specs = {s.name: s for s in found.parameters}
        problems = {}
        for name, value in request.values.items():
            problem = _problem(specs.get(name), value)
            if problem is not None:
                problems[name] = problem
        return dict(request.values), problems, tuple(found.blockers)

    def plan(self, request: Request) -> PlanResult:
        if request.experiment == REF and self.plan_hook is None:
            self._do("plan", request)
            return transfer_plan(request)
        if request.experiment == REAL_PULSES and self.plan_hook is None:
            self._do("plan", request)
            return real_pulses_plan(request, getattr(self.scene.view, "request", None))
        if request.experiment == REAL_LOCKIN and self.plan_hook is None:
            self._do("plan", request)
            return real_lockin_plan(request)
        return super().plan(request)

    def problem(self, ref: str) -> None:
        return None

    def spec(self, ref: str) -> ExperimentSpec | None:
        """The scene's manifest, or the roles alone of the offer (the connections open on a spec)."""
        found = self.scene.specs.get(ref) or (transfer_spec() if ref == REF else None)
        offer = next((o for o in self.scene.offers if o.ref == ref), None)
        if found is not None or offer is None or not offer.roles:
            return found
        return ExperimentSpec.from_data({
            "entry": "mod:exp",
            "kind": "experiment",
            "name": "Transfer curve",
            "roles": [{"name": n, "kind": k, "methods": []} for n, k in offer.roles],
        })  # fmt: skip

    def form(self, request: Request) -> FormResult:
        """What the form shows: the problems `check` finds (one per field), and the scene's layout."""
        _, problems, _ = self.check(request)
        problems = {**problems, **self._pick_problems(request)}
        found = tuple(_flaw(name, problem) for name, problem in problems.items())
        return FormResult(
            found, self.scene.layout, self.form_error, request, self.form_notes
        )

    def _pick_problems(self, request: Request) -> dict[str, Problem]:
        """What core says of the picks' settings (a number's range), on the field the SDK names:
        `sources[1].points`, or `gate.level` for a role of one channel."""
        spec = self.scene.specs.get(request.experiment)
        found: dict[str, Problem] = {}
        for role in spec.roles if spec else ():
            given = (request.roles or {}).get(role.name)
            picks = given if isinstance(given, (tuple, list)) else [given]
            for index, pick in enumerate(picks):
                if pick is None:
                    continue
                field = f"{role.name}[{index}]" if role.shape == "list" else role.name
                specs = {s.name: s for s in role.settings}
                for name, value in pick.settings.items():
                    problem = _problem(specs.get(name), value)
                    if problem is not None:
                        found[f"{field}.{name}"] = problem
        return found

    def confirm(self, request: Request) -> ConfirmResult:
        """What Before this run shows: the scene's lines."""
        self._do("confirm", request)
        return ConfirmResult(tuple(self.scene.confirm), request=request)

    def folder_name(self, request: Request) -> str:
        found = self._find(request.experiment)
        if found is None:
            return ""
        units = {s.name: s.unit or "" for s in found.parameters}
        return names.run_folder_name(
            datetime(2026, 5, 21, 14, 2, 13),
            names.plain_text(found.name),
            request.name,
            [(n, request.values.get(n), units.get(n, "")) for n in found.in_name],
        )

    def view(self) -> RunSnapshot:
        return self.scene.view if self.begun else make_view()

    def start(self, request: Request) -> str:
        self._do("start", request)
        return RUN

    def abandon(self, reason: str = "", force: bool = False) -> bool:
        self._do("abandon", *((reason, "force") if force else (reason,)))
        return force or not self.scene.wont_end

    def left_behind(self) -> LeftBehind:
        """What a forced `abandon` left (the stuck run's program and an output)."""
        return LeftBehind(
            workers=(4242,), instruments=("smu1",), not_safe=("gate 3.000 V",)
        )

    def replay(self) -> None:
        self.begun = True
        run = self.scene.view.run
        if self.on_change is not None:
            self.on_change()
        points = list(self.scene.points)
        if self.on_points is not None:
            for at in range(0, len(points), 20):
                self.on_points(run, points[at : at + 20])
        if self.on_log is not None:
            for text in self.scene.log:
                self.on_log(run, dict(text))


def _described(
    request: Request, offers: Sequence[Offer], spec: Any = None
) -> Described | None:
    """What the core's queue keeps of a run without a copy as it is added."""
    ref = request.experiment
    for offer in offers:
        if offer.ref == ref and offer.problem is None:
            block = spec(ref) if spec else None
            name = names.plain_text(offer.name)
            roles = (RoleSpec(n, kind, ()) for n, kind in offer.roles)
            roles = block.roles if block else tuple(roles)
            return Described(name, offer.parameters, offer.in_name, roles)
    return None


def _stamped(view: QueueView, offers: Sequence[Offer], spec: Any) -> QueueView:
    """`view` as the core has it: each run keeps the description it was added under."""
    found = []
    for entry in view.entries:
        request = entry.request
        if request and request.described is None:
            described = _described(request, offers, spec)
            entry = replace(entry, request=replace(request, described=described))
        found.append(entry)
    return replace(view, entries=tuple(found))


class FakeQueue:
    """A `RunQueue` that says what it was asked. Calls land in `calls` as `(name, *args)`."""

    def __init__(
        self, control: Any, on_change: Callable[[], None] | None = None
    ) -> None:
        self.control = control
        self.on_change = on_change
        self.calls: list[tuple[Any, ...]] = []
        self.threads: dict[str, str] = {}
        self.refuse: dict[str, Exception] = {}
        self.current = make_queue_view()
        self.series: tuple[tuple, tuple | None] = ((1.0, 2.0, 3.0), None)
        self.shared: tuple[str, ...] = ("vds",)  # what `shared_targets` answers
        self.note: Problem | None = None  # what `series_note` answers
        self.order: list[str] = []
        self.gate: threading.Event | None = None  # `add` and `run` wait for it when set
        self._ids = itertools.count(1)
        self.epoch = 0

    def renew(self) -> int:
        self.epoch += 1
        return self.epoch

    def _added(self, entries: list[QueueEntry], follow: int | None) -> None:
        """As the core: the queue goes on with them when `follow` says so and nothing waited."""
        now = self.current
        alone = not (now.entries or now.on or now.held)
        on = now.on or (alone and follow == self.epoch)
        self._put([*now.entries, *entries], on=on)
        self._changed()

    def _do(self, name: str, *args: Any) -> None:
        self.threads[name] = threading.current_thread().name
        self.calls.append((name, *args))
        if name in self.refuse:
            raise self.refuse[name]

    def called(self, name: str) -> list[tuple[Any, ...]]:
        return [call[1:] for call in self.calls if call[0] == name]

    def _changed(self) -> None:
        if self.on_change is not None:
            self.on_change()

    def _entries(self) -> list[QueueEntry]:
        return list(self.current.entries)

    def _index(self, entry_id: int) -> int | None:
        return next(
            (i for i, e in enumerate(self.current.entries) if e.id == entry_id), None
        )

    def _kept(self) -> dict[str, Any]:
        """The view's fields but `waiting`, which follows the entries."""
        return {k: v for k, v in self.current.__dict__.items() if k != "waiting"}

    def _put(self, entries: list[QueueEntry], **more: Any) -> None:
        self.current = make_queue_view(
            **{**self._kept(), **more, "entries": tuple(entries)}
        )

    def add(
        self, request: Request, *, back: bool = False, follow: int | None = None
    ) -> QueueEntry:
        self._do("add", request)
        if self.gate is not None:
            assert self.gate.wait(30)
        value = request.values.get("vds")
        entry = make_entry(next(self._ids), value, request.experiment, request=request)
        self._added([entry], follow)
        return entry

    def series_values(
        self, request: Request, parameter: str, text: str, settle: Any = None
    ) -> tuple:
        self._do("series_values", request, parameter, text, settle)
        return self.series

    def sets_temperature(self, request: Request, parameter: str) -> bool:
        return parameter == "temperature"

    def add_series(
        self,
        request: Request,
        parameter: str,
        text: str,
        *,
        wait_between: bool = False,
        settle: Any = None,
        follow: int | None = None,
    ) -> tuple[QueueEntry, ...]:
        self._do("add_series", request, parameter, text, wait_between, settle)
        entries = tuple(
            make_entry(next(self._ids), value, request.experiment)
            for value in self.series[0]
        )
        mixed: list[QueueEntry] = []
        for entry in entries:
            if wait_between and mixed:
                mixed.append(make_hold(next(self._ids)))
            mixed.append(entry)
        self._added(mixed, follow)
        return entries

    def shared_targets(self, ids: Sequence[int]) -> tuple[str, ...]:
        self._do("shared_targets", tuple(ids))
        return self.shared

    def series_runs(
        self, requests: Sequence[Request], parameter: str, steps: int
    ) -> int:
        return steps * len(requests)

    def series_note(self, parameter: str) -> Problem | None:
        self._do("series_note", parameter)
        return self.note

    def repeat_series(
        self,
        ids: Sequence[int],
        parameter: str,
        text: str,
        *,
        wait_between: bool = False,
        settle: Any = None,
    ) -> tuple[QueueEntry, ...]:
        """The runs `ids` become one block per value of `series`, at the first one's place."""
        self._do("repeat_series", tuple(ids), parameter, text, wait_between, settle)
        chosen = [e for e in self._entries() if e.id in ids]
        entries = tuple(
            make_entry(next(self._ids), value, e.request.experiment)
            for value in self.series[0]
            for e in chosen
        )
        mixed: list[QueueEntry] = []
        for n, entry in enumerate(entries):
            if wait_between and n and n % len(chosen) == 0:
                mixed.append(make_hold(next(self._ids)))
            mixed.append(entry)
        rest = [e for e in self._entries() if e.id not in ids]
        at = min(i for i, e in enumerate(self._entries()) if e.id in ids)
        self._put([*rest[:at], *mixed, *rest[at:]])
        self._changed()
        return entries

    def remove_series(self, series: str) -> int:
        self._do("remove_series", series)
        mine = [
            e
            for e in self._entries()
            if e.kind == "run" and (e.request.series or {}).get("id") == series
        ]
        if not mine:
            raise KeyError(series)
        self._put([e for e in self._entries() if e not in mine])
        self._changed()
        return len(mine)

    def add_hold(self, before: int) -> QueueEntry:
        self._do("add_hold", before)
        index = self._index(before)
        entries = self._entries()
        if index is None or entries[index].kind != "run":
            raise KeyError(before)
        if index and entries[index - 1].kind == "hold":
            return entries[index - 1]
        hold = make_hold(next(self._ids))
        entries.insert(index, hold)
        self._put(entries)
        self._changed()
        return hold

    def move(self, entry_id: int, by: int) -> None:
        self._do("move", entry_id, by)
        index = self._index(entry_id)
        if index is None:
            raise KeyError(entry_id)
        entries = self._entries()
        # as the core's: a run trades places with a run, and holds stay where they are
        slots = [
            n
            for n, entry in enumerate(entries)
            if entry.kind == "run" or entries[index].kind == "hold"
        ]
        at = slots.index(index)
        moving = [entries[n] for n in slots]
        moving.insert(max(0, min(len(slots) - 1, at + by)), moving.pop(at))
        for n, entry in zip(slots, moving, strict=True):
            entries[n] = entry
        self._put(entries)
        self._changed()

    def remove(self, entry_id: int) -> None:
        self._do("remove", entry_id)
        index = self._index(entry_id)
        if index is None:
            raise KeyError(entry_id)
        entries = self._entries()
        del entries[index]
        self._put(entries)
        self._changed()

    def take(self, entry_id: int) -> Request:
        self._do("take", entry_id)
        index = self._index(entry_id)
        if index is None:
            raise KeyError(entry_id)
        entries = list(self.view().entries)  # as added: with their descriptions
        entry = entries.pop(index)
        self._put(entries)
        self._changed()
        return entry.request

    def clear(self) -> None:
        self._do("clear")
        self.renew()
        self.order.append("queue cleared")
        self._put([], held=None, on=False, position=None, total=None)
        self._changed()

    def run(self, seen: int = 0, epoch: int | None = None) -> None:
        if epoch not in (None, self.epoch):
            return
        self._do("run")
        if self.gate is not None:
            assert self.gate.wait(30)
        count = len(self.current.entries)
        self._put(self._entries(), on=True, held=None, position=1, total=count)
        self._changed()

    def stop(self) -> bool:
        self._do("stop")
        self.renew()
        if not self.current.on:
            return False
        self.order.append("queue held")
        self._put(self._entries(), held=Problem("held-stopped"), on=False)
        self._changed()
        return True

    def hold_after(self, on: bool) -> None:
        self._do("hold_after", on)
        self._put(self._entries(), hold_after=on)
        self._changed()

    def proceed(self, seen: int = 0, epoch: int | None = None) -> None:
        if epoch not in (None, self.epoch):
            return
        self._do("proceed")
        self._put(self._entries(), held=None, on=True)
        self._changed()

    def view(self) -> QueueView:
        control = self.control
        return _stamped(self.current, control.offer_list, control.spec)

    def close(self) -> None:
        self._do("close")
        self.order.append("queue closed")

    def show(self, **changes: Any) -> None:
        """Change the view and tell the bridge, as the core does (the calling thread)."""
        self.current = make_queue_view(**{**self._kept(), **changes})
        self._changed()


class StillQueue:
    """A `RunQueue` that shows the scene's queue and does nothing when asked (calls recorded)."""

    def __init__(
        self,
        scene: Scene,
        control: Any = None,
        on_change: Callable[[], None] | None = None,
    ) -> None:
        self.scene, self.control, self.on_change = scene, control, on_change
        self._control = control
        self.calls: list[tuple[Any, ...]] = []
        self.begun = False
        self.epoch = 0
        self.shared: tuple[str, ...] = ("vds",)  # `shared_targets` answers
        self.note: Problem | None = None  # `series_note` answers

    def renew(self) -> int:
        return self.epoch

    def view(self) -> QueueView:
        if not self.begun:
            return make_queue_view()
        return _stamped(self.scene.queue, self.scene.offers, self._control.spec)

    def add(
        self, request: Request, *, back: bool = False, follow: int | None = None
    ) -> QueueEntry:
        self.calls.append(("add", request))
        return entries(float(request.values.get("vds", 0.1)))[0]  # type: ignore[arg-type]

    def series_values(
        self, request: Request, parameter: str, text: str, settle: Any = None
    ) -> tuple:
        """What the core says of the text: its own `RunQueue.series_values`, which only
        needs the experiment's parameters (`_spec_of`, here from the scene's offers)."""
        self.calls.append(("series_values", request, parameter, text, settle))
        return RunQueue.series_values(self, request, parameter, text, settle)  # type: ignore[arg-type]

    # the pure series functions are the core's own (they read the experiment's parameters
    # through `_spec_of`, the instruments' controllers through `_control`)
    _series_spec = RunQueue._series_spec
    _setting_spec = RunQueue._setting_spec
    _block = RunQueue._block
    _over_temperature = RunQueue._over_temperature
    sets_temperature = RunQueue.sets_temperature
    controllers = RunQueue.controllers
    series_runs = RunQueue.series_runs

    def _spec_of(self, request: Request) -> Described | None:
        return request.described or _described(request, self.scene.offers)

    def add_series(
        self,
        request: Request,
        parameter: str,
        text: str,
        *,
        wait_between: bool = False,
        settle: Any = None,
        follow: int | None = None,
    ) -> tuple:
        self.calls.append(
            ("add_series", request, parameter, text, wait_between, settle)
        )
        return ()

    def shared_targets(self, ids: Sequence[int]) -> tuple[str, ...]:
        self._record("shared_targets", tuple(ids))
        return self.shared

    def series_note(self, parameter: str) -> Problem | None:
        return self.note

    def repeat_series(
        self,
        ids: Sequence[int],
        parameter: str,
        text: str,
        *,
        wait_between: bool = False,
        settle: Any = None,
    ) -> tuple:
        self._record("repeat_series", tuple(ids), parameter, text, wait_between, settle)
        return ()

    def remove_series(self, series: str) -> int:
        self._record("remove_series", series)
        return 0

    def add_hold(self, before: int) -> QueueEntry:
        self._record("add_hold", before)
        return make_hold(0)

    def take(self, entry_id: int) -> Request:
        self.calls.append(("take", entry_id))
        found = _stamped(self.scene.queue, self.scene.offers, self._control.spec)
        for entry in found.entries:
            if entry.id == entry_id:
                return entry.request
        raise KeyError(entry_id)

    def _record(self, name: str, *args: Any) -> None:
        self.calls.append((name, *args))

    def move(self, entry_id: int, by: int) -> None:
        self._record("move", entry_id, by)

    def remove(self, entry_id: int) -> None:
        self._record("remove", entry_id)

    def clear(self) -> None:
        self._record("clear")

    def run(self, seen: int = 0, epoch: int | None = None) -> None:
        self._record("run")

    def stop(self) -> bool:
        self._record("stop")
        return False

    def hold_after(self, on: bool) -> None:
        self._record("hold_after", on)

    def proceed(self, seen: int = 0, epoch: int | None = None) -> None:
        self._record("proceed")

    def close(self) -> None:
        self._record("close")

    def replay(self) -> None:
        self.begun = True
        if self.on_change is not None:
            self.on_change()


@dataclass
class Seams:
    """What a state gives the context: `control_factory` and `queue_factory` (set them on the
    `AppContext`), the `tools.fakes.instruments` state to show beside them (`instruments`), the experiment to
    open (`opened`) and `replay()`, which tells the bridges the points, log and queue once the
    project is open and the offers read. `controls` and `queues` are what the factories made."""

    name: str
    scene: Scene
    controls: list[StillControl] = field(default_factory=list)
    queues: list[StillQueue] = field(default_factory=list)

    @property
    def instruments(self) -> str:
        return self.scene.instruments

    @property
    def opened(self) -> str:
        return self.scene.opened

    def control_factory(self, live: Any, folders: Any, **kwargs: Any) -> StillControl:
        control = StillControl(self.scene, live, folders, **kwargs)
        self.controls.append(control)
        return control

    def queue_factory(
        self, control: Any, on_change: Callable[[], None] | None = None
    ) -> StillQueue:
        queue = StillQueue(self.scene, control, on_change)
        self.queues.append(queue)
        return queue

    def drive(self, run: Any) -> None:
        """Ask the leaving question of the scene on the `Run` bridge `run` the way a way out
        does (`gate`, Leave, then, when the run will not end, the late "Leave anyway");
        wait for `driven(run)`. Call it once the run and the queue were read.
        Its clock is frozen, the stop taking 11 s of it."""
        if self.scene.confirm:
            self._ask(run)
        want = self.scene.leaving
        if not want:
            return
        now = [run.clock()]
        run.clock = lambda: now[0]
        run.gate(lambda: None)
        if want == "asking":
            return
        run.leaveConfirm()
        now[0] += 11.0
        run._leave.tick()
        if want == "stuck":
            run.leaveAnyway()

    def fill(self, run: Any) -> None:
        """The form of `run` holds the scene's file, read from a disk that has changed since (no
        file is read or written here), and a sample."""
        form = run._form
        if self.scene.file is not None and form is not None:
            data = PULSES_TEXT
            form.values["table"] = {
                **self.scene.file,
                "data": data,
                "sha256": hashlib.sha256(data).hexdigest(),
            }
            form.disk["table"] = (0, len(data))
            form.changed.add("table")
            run._edit.files.moved(form)
        if not form.sample:
            run.setSample("S12")  # the dialog says whose it is

    def _ask(self, run: Any) -> None:
        """Before this run on `run`: the form is filled and Start is pressed: the dialog asks the
        control, which answers the scene's lines."""
        self.fill(run)
        run.start()

    def driven(self, run: Any) -> bool:
        """True once `run` says what the scene's leaving state promises."""
        if self.scene.confirm and not (run.confirming and run.confirmation):
            return False
        want = self.scene.leaving
        if not want:
            return True
        return run.leaving == want and (want == "asking" or bool(run.leaveCanForce))

    def replay(self) -> None:
        if self.controls:
            self.controls[-1].replay()
        if self.queues:
            self.queues[-1].replay()


def seams(name: str) -> Seams:
    """The seams of state `name` (a key of `STATES`)."""
    return Seams(name, STATES[name]())
