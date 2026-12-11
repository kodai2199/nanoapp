"""Private: runs for the Runs screen pictures (`tools/shots.py`) and nothing else; the app never imports it.

The `Runs` bridge reads a project's folder, so the fake is plain data on disk: run folders written
the way core writes them (`RecordWriter`, then `table.seal`), no change to the bridge. Two views
need the bridge held or refused: `install` does that by replacing one function for the length of
the picture and hands back the way to put it back. Nothing here opens an instrument or the real
trash.
"""

from __future__ import annotations

import math
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from nanoapp_core import table
from nanoapp_core.record import RecordWriter

KINDS = ("list", "empty", "loading", "refused", "all", "selected", "all-selected")
OTHER_PROJECTS = (
    "fake-b",
    "fake-c",
)  # `all` spreads the runs over the project and these

COLUMNS = [
    {"name": "vg", "unit": "V"},
    {"name": "i", "unit": "A"},
    {"name": "elapsed", "unit": "s"},
]
LOG = (
    ("info", "core", "Run started."),
    ("info", "sim-source-meter", "Gate set to -1.0 V."),
    ("warning", "sim-source-meter", "Drain current close to the compliance limit."),
    ("info", "core", "Run ended."),
)
FAILED = (
    "The source meter stopped answering after 14 points.\n"
    "  File 'sim_source_meter.py', line 88, in read\n"
    "TimeoutError: no reply from GPIB0::24::INSTR within 5 s"
)


def _stamp(day: int, minute: int, second: int = 0) -> str:
    return f"2026-05-{day:02d}T10:{minute:02d}:{second:02d}.000+00:00"


def _record(
    project: str,
    *,
    started: str,
    ended: str | None,
    state: str = "done",
    name: str,
    sample: str,
    experiment: str = "Transfer curve",
    notes: str = "",
    safe: bool | None = True,
    not_safe: tuple[str, ...] = (),
    error: str | None = None,
    simulated: bool = False,
    no_limits: tuple[str, ...] = (),
    plots: tuple[tuple[str, str], ...] = (("vg", "i"),),
) -> dict[str, Any]:
    bench: dict[str, Any] = {
        "roles": [
            {
                "name": "gate",
                "role": "SourceMeter",
                "instrument": "keithley",
                "channel": "a",
            },
            {
                "name": "drain",
                "role": "SourceMeter",
                "instrument": "keithley",
                "channel": "b",
            },
        ],
        "instruments": [
            {
                "name": "keithley",
                "plugin": "sim-source-meter" if simulated else "keithley-2636",
                "simulated": simulated,
                "limits": {"gate": {"max_voltage": 10, "max_step": 0.5}, "drain": {}},
            }
        ],
        "safe": safe,
        "not_safe": list(not_safe),
        "no_limits": {"instruments": list(no_limits), "text": "x"}
        if no_limits
        else None,
    }
    return {
        "run": f"id-{started}",
        "name": name,
        "sample": sample,
        "notes": notes,
        "user": {"folder": "anna-rossi", "name": "Anna Rossi"},
        "project": project,
        "made_by": {
            "kind": "experiment",
            "plugin": "transfer-curve",
            "entry": "transfer_curve:transfer_curve:tagged",
            "name": experiment,
        },
        "parameters": [
            {"name": "vds", "value": 0.1, "unit": "V"},
            {"name": "vg_from", "value": -1.0, "unit": "V"},
            {"name": "vg_to", "value": 2.0, "unit": "V"},
            {"name": "step", "value": 0.075, "unit": "V"},
        ],
        "columns": COLUMNS,
        "plots": [list(plot) for plot in plots],
        "in_name": ["vds"],
        "started": started,
        "state": state,
        "ended": ended,
        "error": error,
        "source": {"bench": bench},
    }


def _write(folder: Path, points: int, log: tuple, **fields: Any) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    record = _record(folder.parent.name, **fields)
    state, ended = record.pop("state"), record.pop("ended")
    writer = RecordWriter(folder, record)
    writer.points(
        [
            {
                "vg": -1.0 + 3.0 * k / max(1, points - 1),
                "i": 2e-9
                + 4e-8 * (1 + math.tanh(3.0 * (-1.0 + 3.0 * k / max(1, points - 1)))),
                "elapsed": k * 0.4,
            }
            for k in range(points)
        ]
    )
    for level, source, message in log:
        writer.log(level, source, message)
    if state == "running":  # the app ended here: no ending, no table
        writer.close(state="running", ended=None)
        return
    final = writer.close(state=state, ended=ended)
    table.seal(folder, final)


def write(project: Path, kind: str = "list") -> None:
    """Write the runs of `kind` into a project folder that holds none yet: newest first, `empty` none.

    `all` shares the runs between the project and two others beside it (`OTHER_PROJECTS`).
    Nothing is ever removed: a project that already has runs is refused."""
    if any(project.glob("run-*")):
        raise FileExistsError(
            f"{project} already holds runs: give the fake a fresh project folder"
        )
    if kind == "empty":
        return
    runs: tuple[dict[str, Any], ...] = (
        {
            "name": "S20",
            "sample": "chip 4",
            "n": 41,
            "log": LOG,
            "notes": "Gate leak below 1 nA.",
            "plots": (("vg", "i"), ("vg", "elapsed")),
        },
        {
            "name": "S19",
            "sample": "chip 4",
            "n": 41,
            "log": LOG,
            "experiment": "Output curve",
        },
        {"name": "S18", "sample": "chip 3", "n": 17, "log": LOG, "state": "aborted"},
        {
            "name": "S17",
            "sample": "chip 3",
            "n": 14,
            "log": LOG,
            "state": "failed",
            "error": FAILED,
        },
        {
            "name": "S16",
            "sample": "chip 3",
            "n": 22,
            "log": LOG,
            "safe": False,
            "not_safe": ("gate", "drain"),
        },
        {
            "name": "S15",
            "sample": "chip 2",
            "n": 9,
            "log": LOG,
            "state": "running",
            "ended": None,
        },
        {
            "name": "S14",
            "sample": "chip 2",
            "n": 41,
            "log": LOG,
            "simulated": True,
            "no_limits": ("keithley",),
        },
        {"name": "S13", "sample": "chip 2", "n": 41, "log": LOG},
    )
    homes = [project]
    if kind in ("all", "all-selected"):
        homes += [project.parent / name for name in OTHER_PROJECTS]
    for number, spec in enumerate(reversed(runs)):
        spec = dict(spec)
        points, log = spec.pop("n"), spec.pop("log")
        minute = 5 * number
        spec.setdefault("started", _stamp(21, minute))
        spec.setdefault("ended", _stamp(21, minute, 40))
        home = homes[number % len(homes)]
        _write(home / f"run-{number + 1}", points, log, **spec)


def install(kind: str) -> Callable[[], None]:
    """Make the bridge behave as `kind` asks; the returned function puts everything back.

    `loading`: reading the list waits until put back. `refused`: the trash refuses. `all`: the
    list opens in scope `all`. `selected`: the first three runs listed are selected. `all-selected`: both."""
    from nanoapp.bridges.runs import bridge as runs_module
    from nanoapp.bridges import trash

    if kind == "loading":
        gate = threading.Event()
        real = runs_module._read_list  # noqa: SLF001

        def waiting(*args: Any, **kwargs: Any) -> Any:
            gate.wait(30)
            return real(*args, **kwargs)

        runs_module._read_list = waiting  # noqa: SLF001

        def undo() -> None:
            gate.set()
            runs_module._read_list = real  # noqa: SLF001

        return undo
    if kind == "refused":
        move = trash.move_to_trash
        trash.move_to_trash = lambda folder: (False, "no trash folder was found")

        def put_back() -> None:
            trash.move_to_trash = move

        return put_back
    if kind in ("all", "selected", "all-selected"):
        return _install_view(runs_module.Runs, kind)
    return lambda: None


def _install_view(bridge: Any, kind: str) -> Callable[[], None]:
    """Make the `Runs` bridge start in scope `all`, or select three rows once listed."""
    load, done = bridge._load, bridge._listed  # noqa: SLF001
    if kind in ("all", "all-selected"):

        def scoped(self: Any) -> None:
            if self._scope != "all":  # noqa: SLF001
                self._scope = "all"  # noqa: SLF001
                self.scopeChanged.emit()
            load(self)

        bridge._load = scoped  # noqa: SLF001
    if kind in ("selected", "all-selected"):

        def listed(self: Any, outcome: Any, epoch: int) -> None:
            done(self, outcome, epoch)
            rows = self.rows
            if len(rows) >= 3 and not self.selection:
                self.select(rows[0]["folder"])
                self.extendTo(rows[2]["folder"])

        bridge._listed = listed  # noqa: SLF001

    def undo() -> None:
        bridge._load, bridge._listed = load, done  # noqa: SLF001

    return undo
