"""Helpers for the analyses tests: plugins made of
manifest blocks, and stored runs written the way the runner writes them."""

from __future__ import annotations

import itertools
import sys
import time
from pathlib import Path

from nanoapp_core import plugins, table
from nanoapp_core.record import RECORD_FORMAT, RecordWriter
from nanoapp_sdk.spec import FORMAT
from nanoapp_sdk.tooling import manifest

TESTS = Path(__file__).resolve().parents[1]
TEST_PLUGINS = TESTS / "plugins"
REAL_PLUGINS = TESTS.parents[2] / "plugins"
ENV = {"offline": True, "python": sys.executable}
EXPERIMENT = "transfer-curve:transfer_curve:transfer_curve"
WAIT = 20.0

_counter = itertools.count(1)


def analysis_block(
    ref: str,
    name: object,
    columns: dict,
    *,
    min: int = 1,
    max: int | None = None,
    optional: tuple[str, ...] = (),
    parameters: list | None = None,
) -> dict:
    """One analysis manifest block. `columns` is `{input column: unit}`."""
    wanted = {
        column: ({"unit": unit, "optional": True} if column in optional else unit)
        for column, unit in columns.items()
    }
    runs: dict = {"argument": "runs", "min": min}
    if max is not None:
        runs["max"] = max
    runs["columns"] = wanted
    return {
        "entry": ref,
        "kind": "analysis",
        "format": FORMAT,
        "name": name,
        "runs": runs,
        "columns": [{"name": "run", "unit": ""}],
        "plots": [],
        "parameters": parameters or [],
    }


def experiment_block(ref: str, name: str, analyses: tuple[str, ...] = ()) -> dict:
    block = {
        "entry": ref,
        "kind": "experiment",
        "format": FORMAT,
        "name": name,
        "roles": [],
        "columns": [{"name": "vg", "unit": "V"}],
        "plots": [],
    }
    if analyses:
        block["analyses"] = list(analyses)
    block["parameters"] = []
    return block


def plugin_of(tmp_path: Path, name: str, blocks: list[dict]):
    """A plugin folder `name` holding `blocks`, read back as a `Plugin`."""
    folder = tmp_path / "plugins" / name
    folder.mkdir(parents=True)
    refs = ", ".join(f'"{b["entry"]}"' for b in blocks)
    (folder / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "1.0"\n\n[tool.nanoapp]\n'
        f"entries = [{refs}]\n\n{manifest.render(blocks)}",
        encoding="utf-8",
    )
    (plugin,) = [p for p in plugins.find([tmp_path / "plugins"]) if p.name == name]
    assert plugin.problem is None, plugin.problem
    return plugin


def record_of(
    columns: dict[str, str],
    *,
    experiment: tuple[str, str] = ("exp", "exp:run"),
    **fields: object,
) -> dict:
    """A record dict as far as `offers` reads one: its columns and who made it (plugin, entry)."""
    plugin, entry = experiment
    record = {
        "format": RECORD_FORMAT,
        "run": f"r{next(_counter)}",
        "made_by": {"kind": "experiment", "plugin": plugin, "entry": entry},
        "columns": [{"name": n, "unit": u} for n, u in columns.items()],
    }
    record.update(fields)
    return record


def make_run(
    project: Path,
    folder: str,
    rows: list[dict],
    units: dict[str, str],
    *,
    run: str | None = None,
    name: str = "",
    sample: str = "",
    parameters: dict | None = None,
    user: str = "giulio",
    experiment: tuple[str, str] = ("transfer-curve", "transfer_curve:transfer_curve"),
    started: str = "2026-12-01T10:00:00.000+00:00",
    project_name: str | None = None,
    inputs: list[dict] | None = None,
) -> Path:
    """A finished, sealed run in `project`, written as the runner writes one; with `inputs`
    (``source.inputs`` rows) it is an analysis of those runs."""
    path = project / folder
    path.mkdir(parents=True)
    record = {
        "run": run or f"run{next(_counter)}",
        "name": name,
        "sample": sample,
        "notes": "",
        "user": {"folder": user, "name": user.title()},
        "project": project_name or project.name,
        "made_by": {
            "kind": "experiment",
            "plugin": experiment[0],
            "version": "0.1.0",
            "entry": experiment[1],
            "name": "Transfer curve",
            "sdk": "1.0",
        },
        "parameters": [
            {"name": k, "value": v, "unit": ""} for k, v in (parameters or {}).items()
        ],
        "columns": [{"name": n, "unit": u} for n, u in units.items()],
        "plots": [],
        "in_name": [],
        "started": started,
        "offset": "+00:00",
        "error": None,
        "app": {"core": "0.1.0"},
        "source": {
            "bench": {
                "roles": [],
                "started_kept": [],
                "instruments": [],
                "safe": True,
                "not_safe": [],
                "no_limits": None,
            }
        },
    }
    if inputs is not None:
        record["made_by"].update(kind="analysis", entry="ana:a", plugin="ana")
        record["source"] = {"inputs": inputs}
    writer = RecordWriter(path, record)
    writer.points(rows)
    final = writer.close(state="done")
    table.seal(path, final)
    return path


def sweep(n: int = 5, *, scale: float = 1.0, vg0: float = -1.0) -> list[dict]:
    """A gate sweep of `n` points: vg from `vg0` up by 1 V, ids = `scale` * (vg - vg0)."""
    return [{"vg": vg0 + i, "ids": scale * i, "elapsed": 0.1 * i} for i in range(n)]


def wait_for(predicate, timeout: float = WAIT) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()
