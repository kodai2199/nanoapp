"""Fixtures and helpers for the Runs bridge tests (M6 step 7a).

`make_record_run` writes a run the way the core does: its `RecordWriter` for `run.json`, the point journal and
the log, then `table.seal` for the points table. `quick_run` writes only `run.json` (a thousand of them are fast).
`rig` is a user with a project and a `Runs` bridge on them; the trash and the file manager are always replaced.
"""

from __future__ import annotations

import importlib
import json
import threading
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import shiboken6
from PySide6.QtCore import QObject, Signal
from nanoapp_core import table
from nanoapp_core.record import RECORD_FORMAT, RecordWriter
from nanoapp_core.store import Store
from nanoapp.bridges.runs import Runs

from tests.bridges_support import Set, make_project, until


class Offers(QObject):
    """What `Runs` reads of the `Experiments` bridge: `offers` and `offersChanged`."""

    offersChanged = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.offers: list[dict] = []


class _RunsModules:
    """The modules of `nanoapp.bridges.runs` as one, for a test that reads or swaps one of
    their names: a name is read from the first module that has it and set in every one that
    does (a name imported by several is looked up in each of them)."""

    _MODULES = (
        "bridge",
        "common",
        "labels",
        "listing",
        "notes",
        "opened",
        "reading",
        "rowlist",
        "selection",
        "tidying",
        "wording",
        "writes",
        "writing",
    )

    def _having(self, name: str) -> list[Any]:
        found = [
            importlib.import_module(f"nanoapp.bridges.runs.{one}")
            for one in self._MODULES
        ]
        return [module for module in found if hasattr(module, name)]

    def __getattr__(self, name: str) -> Any:
        having = self._having(name)
        if not having:
            raise AttributeError(name)
        return getattr(having[0], name)

    def __setattr__(self, name: str, value: Any) -> None:
        having = self._having(name)
        if not having:
            raise AttributeError(name)
        # what monkeypatch undoes with `delattr`: each set is put back, last first
        self.__dict__.setdefault("_saved", {}).setdefault(name, []).append(
            [(module, getattr(module, name)) for module in having]
        )
        for module in having:
            setattr(module, name, value)

    def __delattr__(self, name: str) -> None:
        for module, value in self.__dict__["_saved"][name].pop():
            setattr(module, name, value)


runs_module = _RunsModules()

PROJECT = "g"
COLUMNS = [
    {"name": "vg", "unit": "V"},
    {"name": "i", "unit": "A"},
    {"name": "elapsed", "unit": "s"},
]


def stamp(minute: int, second: int = 0, day: int = 1) -> str:
    return f"2026-05-{day:02d}T10:{minute:02d}:{second:02d}.000+00:00"


def record_of(
    *,
    state: str = "done",
    started: str = stamp(0),
    ended: str | None = stamp(1, 4),
    experiment: str = "Transfer curve",
    name: str = "S12",
    sample: str = "chip 4",
    notes: str = "",
    parameters: tuple = (("vds", 0.1, "V"), ("start", 0.0, "V"), ("stop", 2.0, "V")),
    in_name: tuple = ("vds",),
    safe: bool | None = True,
    not_safe: tuple = (),
    error: str | None = None,
    error_code: str | None = None,
    error_facts: dict | None = None,
    simulated: bool = False,
    no_limits: tuple = (),
    plots: tuple = (("vg", "i"),),
    entry: str = "scenarios:scenarios:tagged",
    series: dict | None = None,
) -> dict[str, Any]:
    """A record with the fields the runner writes (what the core's tests and its writer know)."""
    plugin = "scenarios"
    if entry.count(":") == 2:  # an offer's ref: the runner records its two halves
        plugin, _, entry = entry.partition(":")
    record = {
        "run": f"id-{started}",
        "name": name,
        "sample": sample,
        "notes": notes,
        "user": {"folder": "u", "name": "u"},
        "project": PROJECT,
        "made_by": {
            "kind": "experiment",
            "plugin": plugin,
            "entry": entry,
            "name": experiment,
        },
        "parameters": [{"name": n, "value": v, "unit": u} for n, v, u in parameters],
        "roles": [
            {"name": "gate", "role": "SourceMeter", "instrument": "m", "channel": "a"},
            {
                "name": "drain",
                "role": "SourceMeter",
                "instrument": "m",
                "channel": None,
            },
        ],
        "instruments": [
            {
                "name": "m",
                "plugin": "file-source-meter",
                "simulated": simulated,
                "limits": {"gate": {"max_voltage": 10, "max_step": 0.5}, "drain": {}},
            }
        ],
        "columns": COLUMNS,
        "plots": [list(plot) if isinstance(plot, tuple) else plot for plot in plots],
        "in_name": list(in_name),
        "started": started,
        "state": state,
        "ended": ended,
        "safe": safe,
        "not_safe": list(not_safe),
        "error": error,
        **(
            {"error_code": error_code, "error_facts": error_facts or {}}
            if error_code
            else {}
        ),
        "no_limits": {"instruments": list(no_limits), "text": "x"}
        if no_limits
        else None,
        **({"series": series} if series else {}),
    }
    instruments = {
        key: record.pop(key)
        for key in (
            "roles",
            "started_kept",
            "instruments",
            "safe",
            "not_safe",
            "no_limits",
        )
        if key in record
    }
    record["source"] = {"bench": instruments}
    return record


def quick_run(folder: Path, **fields: Any) -> Path:
    """Only `run.json`: what the list reads."""
    folder.mkdir(parents=True, exist_ok=True)
    Store(folder / "run.json", None).write(
        {"format": RECORD_FORMAT, "points": 0, **record_of(**fields)}
    )
    return folder


def make_record_run(
    folder: Path,
    *,
    points: int = 5,
    log: tuple[tuple[str, str, str], ...] = (("info", "core", "started"),),
    **fields: Any,
) -> Path:
    """A run written by the core's writer: points, log and ending; sealed unless it was left running."""
    folder.mkdir(parents=True, exist_ok=True)
    record = record_of(**fields)
    state, ended = record.pop("state"), record.pop("ended")
    writer = RecordWriter(folder, record)
    writer.points(
        [
            {"vg": k * 0.5, "i": 1e-9 * (k + 1), "elapsed": k * 0.1}
            for k in range(points)
        ]
    )
    for level, source, message, *_keyed in log:
        writer.log(level, source, message)
    if state == "running":  # the app ended here: no ending, no table
        writer.close(state="running", ended=None)
        _key_lines(folder, log)
        return folder
    final = writer.close(state=state, ended=ended)
    _key_lines(folder, log)
    table.seal(folder, final)
    return folder


def _key_lines(folder: Path, log: tuple[tuple, ...]) -> None:
    """Add `key` and `args` to the written lines whose item has them (by hand: the line is as
    the core's writer puts it, whatever the writer takes)."""
    if not any(len(item) > 3 for item in log):
        return
    path = folder / "log.jsonl"
    lines = [json.loads(text) for text in path.read_text("utf-8").splitlines()]
    for line, item in zip(lines, log, strict=True):
        if len(item) > 3:
            line["key"], line["args"] = item[3], item[4]
    path.write_text(
        "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines), "utf-8"
    )


@dataclass
class Rig:
    bridges: Set
    runs: Runs
    project: Path
    active: set[Path] = field(default_factory=set)

    def settle(self) -> None:
        until(lambda: not self.runs.loading, what="the list")

    def reload(self) -> None:
        self.runs.reload()
        self.settle()

    def run(self, folder: str, /, **fields: Any) -> Path:
        return quick_run(self.project / folder, **fields)

    def real(self, folder: str, /, **fields: Any) -> Path:
        return make_record_run(self.project / folder, **fields)

    def open(self, folder: Path) -> list[tuple[str, str, dict]]:
        """Open the run; return the `refusedProblem` signals seen (empty on success)."""
        seen: list[tuple[str, str, dict]] = []
        self.runs.refusedProblem.connect(
            lambda action, problem: seen.append(
                (action, problem["code"], problem["facts"])
            )
        )
        done: list[str] = []
        self.runs.done.connect(lambda action, detail: done.append(action))
        self.runs.open(str(folder))
        until(lambda: "open" in done or seen, what="the run to open")
        return seen


def signals(runs: Runs) -> tuple[list[tuple], list[tuple]]:
    """The `(refused, done)` signals the bridge emits from now on: `(action, code, facts)` of each
    problem it refuses with, `(action, detail)` of each thing it did."""
    refused: list[tuple] = []
    done: list[tuple] = []
    runs.refusedProblem.connect(
        lambda action, problem: refused.append(
            (action, problem["code"], problem["facts"])
        )
    )
    runs.done.connect(lambda *a: done.append(a))
    return refused, done


@pytest.fixture
def rig(bridges: Set) -> Iterator[Callable[..., Rig]]:
    """`rig()`: a user, the project `g` open, an empty list, a `Runs` bridge. `rig(enter=False)` stays out."""
    made: list[Runs] = []

    def build(enter: bool = True) -> Rig:
        runs = Runs(bridges.context, bridges.shell)
        made.append(runs)
        active: set[Path] = set()
        bridges.context.active_runs = lambda: set(active)
        if not bridges.shell.user:
            assert bridges.shell.chooseUser(bridges.users.create("u"))
        path = make_project(bridges, PROJECT)
        if enter:
            assert bridges.shell.chooseProject(path)
        project = bridges.shell.current_user().folder / PROJECT
        return Rig(bridges, runs, project, active)

    yield build
    for runs in made:
        if shiboken6.isValid(runs):  # a test may have deleted it, as the app does
            runs.shutdown()


class Held:
    """A job function made to wait: `started` is set when a job is in it, `let_go()` lets it on."""

    def __init__(self) -> None:
        self.started = threading.Event()
        self.gate = threading.Event()

    def let_go(self) -> None:
        self.gate.set()


@pytest.fixture
def held(monkeypatch: pytest.MonkeyPatch) -> Callable[[str], Held]:
    """`held("_read_list")`: the job's function waits until `let_go()`; every held job is let go at the end."""
    made: list[Held] = []

    def hold(name: str) -> Held:
        one = Held()
        made.append(one)
        real = getattr(runs_module, name)

        def waiting(*args: Any, **kwargs: Any) -> Any:
            one.started.set()
            assert one.gate.wait(30)
            return real(*args, **kwargs)

        monkeypatch.setattr(runs_module, name, waiting)
        return one

    yield hold
    for one in made:
        one.let_go()


@pytest.fixture
def shown_folders(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """Replace the file manager by one that succeeds; the list holds the folders it was asked to show."""
    from nanoapp.bridges import settings

    asked: list[Path] = []
    monkeypatch.setattr(
        settings, "open_folder", lambda folder: asked.append(Path(folder)) or True
    )
    return asked


def paths(rows: Collection[dict]) -> list[str]:
    return [Path(row["folder"]).name for row in rows]
