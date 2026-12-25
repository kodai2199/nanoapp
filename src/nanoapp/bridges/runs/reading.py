"""Reading one run to open it (and to use its parameters), in a job: plain data out."""

from __future__ import annotations

import math
from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from nanoapp_core import analyses as core_analyses
from nanoapp_core.datafolder import (
    is_run,
    name_parts_of,
)
from nanoapp_core.record import RUN_FILE, InstrumentsSnapshot, Inputs, read_record
from nanoapp_core.store import read_json
from nanoapp_core.table import StoredRun, open_run

from nanoapp_core.plotmodel import MapSpec, plot_spec
from nanoapp_core.problems import Problem
from nanoapp.bridges.base import line_problem, said
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.labels import (
    column_labels,
    declared_parameters,
    manifest_labels,
)
from nanoapp.bridges.runs.common import LOG_TAIL, outcome_of
from nanoapp.bridges.runs.wording import (
    _choice_label,
    _duration_text,
    _first_line,
    _shown,
    _tags,
    _value_and_unit,
    _value_text,
)
from nanoapp_core.numbers import DASH
from nanoapp_core.plugins import ParamSpec


def _read_record(path: Path) -> dict[str, Any] | None:
    """A run's record, None when `path` is no run (any more)."""
    return read_record(read_json(path / RUN_FILE)).raw if is_run(path) else None


def _instruments_of(record: Mapping[str, Any]) -> InstrumentsSnapshot:
    """The instruments a run's record says it ran on (empty for a record that has none)."""
    source = read_record(record).source
    return source if isinstance(source, InstrumentsSnapshot) else InstrumentsSnapshot()


def _inputs_of(
    folder: Path,
    record: Mapping[str, Any],
    within: Path | None,
    trash: Collection[Path] | None,
) -> list[dict[str, str]]:
    """The runs an analysis's record says it read, as the input card lists them: name, date and
    state (``found`` with its folder, ``trashed`` or ``not found``), each looked up by its id now
    (`resolve_inputs`: a rename or a move is followed). Empty for a record that has no inputs."""
    if not isinstance(read_record(record).source, Inputs):
        return []
    rows = []
    for item in core_analyses.resolve_inputs(folder, within=within, trash=trash):
        found = item.folder if item.state == "found" else None
        rows.append(
            {
                "name": item.input.name,
                "state": item.state,
                "folder": str(found) if found is not None else "",
                "when": _started_of(found) if found is not None else "",
            }
        )
    return rows


def _started_of(folder: Path) -> str:
    """When a run started, as its record says (empty when it cannot be read)."""
    try:
        return str(read_json(folder / RUN_FILE).get("started") or "")
    except OSError, ValueError, AttributeError:
        return ""


def _analyses_of(folder: Path, within: Path | None) -> list[dict[str, Any]]:
    """The analyses that read the run in `folder`, newest first (`analyses_of`): folder, the
    experiment's name as written (a text or one per language), name, when and how they ended."""
    return [
        {
            "folder": str(summary.folder),
            "experiment": summary.experiment,
            "name": summary.name,
            "nameParts": dict(summary.name_parts),  # `_shown_analyses` words it
            "when": summary.started,
            "outcome": outcome_of(summary.state),
        }
        for summary in core_analyses.analyses_of(folder, within=within)
    ]


def _values(table: Any, name: str) -> list[Any]:
    """A column as it is stored (the values a family tells its curves apart by)."""
    return table.column(name).to_pylist() if name in table.column_names else []


def _numbers(table: Any, name: str) -> list[float]:
    """A column as floats; what is no number (text, missing) is NaN, which the plot leaves out."""
    if name not in table.column_names:
        return []
    out = []
    for value in table.column(name).to_pylist():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            out.append(math.nan)
        else:
            out.append(float(value))
    return out


# The unit of each limit the first-party role kinds declare (the record keeps the numbers only).
_LIMIT_UNITS = {
    "max_voltage": "V",
    "max_step": "V",
    "step_delay": "s",
    "current_limit": "A",
}


def _limit_items(limits: object, units: object = None) -> list[dict[str, str]]:
    """A role's limits as the instruments words them: name, value text, unit (the record's own
    `limit_units`, else the table of the first-party kinds)."""
    if not isinstance(limits, Mapping):
        return []
    units = units if isinstance(units, Mapping) else {}
    return [
        {
            "name": str(key),
            "text": _value_text(value),
            "unit": str(units.get(key) or _LIMIT_UNITS.get(key, "")),
        }
        for key, value in limits.items()
    ]


def _limits_text(limits: object) -> str:
    if not isinstance(limits, Mapping):
        return ""
    return ", ".join(f"{key} {_value_text(value)}" for key, value in limits.items())


def _roles(record: Mapping[str, Any], names_without_limits: set[str]) -> list[dict]:
    snapshot = _instruments_of(record)
    instruments = {
        item.get("name"): item
        for item in snapshot.instruments
        if isinstance(item, Mapping)
    }
    found = []
    for role in snapshot.roles:
        if not isinstance(role, Mapping):
            continue
        argument, name, channel = (
            role.get("name"),
            role.get("instrument"),
            role.get("channel"),
        )
        item = instruments.get(name) or {}
        limits = item.get("limits") if isinstance(item.get("limits"), Mapping) else {}
        used = role.get("limits") if isinstance(role.get("limits"), Mapping) else None
        if used is None:  # a role row written without its own limits
            used = limits.get(argument)
        found.append(
            {
                "role": str(argument or ""),
                "instrument": str(name or ""),
                "channel": "" if channel is None else str(channel),
                "wiredTo": str(role.get("wired_to") or ""),
                "limits": _limits_text(used),
                "limitItems": _limit_items(used, role.get("limit_units")),
                "simulated": item.get("simulated") is True,
                "noLimits": name in names_without_limits
                or f"{name}:{channel}" in names_without_limits,
            }
        )
    return found


def _values_of(record: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """`{values, units}`: the parameters a record says, by name."""
    rows = [
        item
        for item in record.get("parameters") or ()
        if isinstance(item, Mapping) and "name" in item
    ]
    return {
        "values": {str(item["name"]): item.get("value") for item in rows},
        "units": {str(item["name"]): item.get("unit") for item in rows},
    }


def _picks_of(record: Mapping[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """The record's roles in the run form's `picks` shape: role -> [{channel, settings,
    atEnd}], a list role's items in order (`sources[0]`, `sources[1]` are `sources`)."""
    found: dict[str, list[dict[str, Any]]] = {}
    for row in _instruments_of(record).roles:
        if not isinstance(row, Mapping) or not row.get("name"):
            continue
        owner, channel = row.get("instrument"), row.get("channel")
        if not owner:
            continue
        settings, units = row.get("settings"), row.get("units")
        found.setdefault(str(row["name"]).partition("[")[0], []).append(
            {
                "channel": str(owner) if channel is None else f"{owner}:{channel}",
                "settings": dict(settings) if isinstance(settings, Mapping) else {},
                "units": dict(units) if isinstance(units, Mapping) else {},
                "atEnd": str(row.get("at_end") or ""),
            }
        )
    return found


def _exports_of(folder: Path) -> list[dict[str, str]]:
    """The files already in the run's `exports/` folder, by name."""
    try:
        entries = sorted(
            (entry for entry in (folder / "exports").iterdir() if entry.is_file()),
            key=lambda entry: entry.name.casefold(),
        )
    except OSError:
        return []
    return [
        {
            "kind": entry.suffix.lstrip(".").lower(),
            "path": str(entry),
            "name": entry.name,
        }
        for entry in entries
    ]


def _log_line(line: dict) -> dict[str, Any]:
    """One log line of the record as the window reads it: its words, its code and facts (`key`,
    `args`) and the problem it carries, said."""
    key = str(line.get("key") or "")
    args = line.get("args")
    args = dict(args) if isinstance(args, dict) else {}
    return {
        "time": str(line.get("time") or ""),
        "level": str(line.get("level") or "info"),
        "source": str(line.get("source") or ""),
        "text": str(line.get("message") or ""),
        "key": key,
        "args": args,
        "said": said(line_problem(key, args)),
    }


def _not_safe_why(not_safe: list, lines: list[dict]) -> list[dict]:
    """For each `notSafe` text the problem the run's log kept for it (`not-safe` lines), said, so
    the page words the driver's own words as the plugin's: `{}` for a plain sentence, and for a
    record written before the lines had them."""
    kept: dict[str, dict] = {}
    for line in lines:
        args = line.get("args")
        if line.get("key") == "not-safe" and isinstance(args, dict):
            said_line = said(line_problem("not-safe", args))
            if said_line:
                kept[str(args.get("problem"))] = said_line
    return [kept.get(str(text), {}) for text in not_safe]


# the log lines that tell the run's reason (a lost instrument's own, or the coded error of any run)
_REASON_KEYS = ("run-error", "stopped-answering")


def _error_details(error: str, lines: list[dict], worded: bool = False) -> str:
    """Where and what, and the last log lines: the text behind "Details". A reason the app
    words itself (`worded`) is not told here, nor again in the lines: the screen puts it first."""
    parts = [] if worded else [error]
    where = next(
        (
            str(line["where"])
            for line in reversed(lines)
            if line.get("level") == "error" and line.get("where")
        ),
        "",
    )
    if where:
        parts.append(where)
    parts.extend(
        f"{line.get('time', '')} {line.get('level', '')} {line.get('source', '')}: {line.get('message', '')}"
        for line in lines[-LOG_TAIL:]
        if not (worded and line.get("key") in _REASON_KEYS)
    )
    return "\n".join(parts)


def _read_to_use(
    path: Path, folder: str, within: Path | None, trash: Collection[Path] | None
) -> tuple[Path, str, Any, list[Path] | None]:
    """What `useParameters` reads of the run in `path`: its record and, for an analysis result,
    the folders of the runs it read (None for an experiment's run; an empty list when one of
    them is gone)."""
    record = _read_record(path)
    if record is None or read_record(record).made_by.get("kind") != "analysis":
        return path, folder, record, None
    found = core_analyses.resolve_inputs(path, within=within, trash=trash)
    here = [item.folder for item in found if item.state == "found" and item.folder]
    return path, folder, record, here if len(here) == len(found) else []


def _choice_labels_of(
    parameters: Sequence[ParamSpec],
) -> dict[str, Mapping[str, object]]:
    """The declared labels of the values of the choice parameters of a run's entry (`name` ->
    `choice_labels`, one text per language): what words a recorded choice on the card."""
    return {
        item.name: item.choice_labels
        for item in parameters
        if isinstance(item.choice_labels, Mapping)
    }


def _worded_choice(
    item: dict[str, Any], given: object, language: str
) -> dict[str, Any]:
    """The card's `item` with a recorded choice worded as its declared label in `language`
    (`given`: the parameter's `choice_labels`); as it is without one."""
    label = _choice_label(given, item.get("value"), language)
    if not label:
        return item
    return {**item, "text": label, "shown": label, "shownUnit": ""}


# what of a record a person changes after the run (`set_notes`, `edit_run`)
_DETAILS = frozenset({"name", "sample", "notes", "name_parts", "changes"})


def _read_changed(
    folder: Path, seen: Mapping[str, Any], read: Callable[[], dict[str, Any]]
) -> dict[str, Any]:
    """The run in `folder` against the record `seen` of it: its `record` alone when no more than
    its details changed, all that `read` says of it otherwise."""
    record = read_record(read_json(folder / RUN_FILE)).raw
    if any(
        record.get(key) != seen.get(key)
        for key in (record.keys() | seen.keys()) - _DETAILS
    ):
        return {"folder": str(folder), **read()}
    return {"folder": str(folder), "record": record}


def _read_opened(
    folder: Path,
    active: bool,
    within: Path | None = None,
    trash: Collection[Path] | None = None,
    plugins: Sequence[Path] = (),
    context: AppContext | None = None,
) -> dict[str, Any]:
    """Open the run (the core completes an interrupted one) and read its table and log. A run
    that is going or ending (`active`) is only read: its record, journal and log as they are
    on disk, nothing completed, sealed or rewritten. `context` finds the plugin that made the run
    (labels its record lacks). `within` is the user's folder: where the runs an
    analysis read, and the analyses that read this run, are looked for (`trash`: where trashed ones are).
    `plugins` are the folders the analysis of a result is looked for in (its declared labels)."""
    if active:
        stored = StoredRun(folder, read_record(read_json(folder / RUN_FILE)).raw, False)
    else:
        stored = open_run(folder)
    record = stored.record
    table = stored.table()
    lines = stored.log()
    state = str(record.get("state") or "")
    ended = record.get("ended")
    started = str(record.get("started") or "")
    seconds = None
    if isinstance(ended, str):
        try:
            seconds = max(
                0.0,
                (
                    datetime.fromisoformat(ended) - datetime.fromisoformat(started)
                ).total_seconds(),
            )
        except ValueError:
            seconds = None
    found = read_record(record)
    experiment = found.made_by
    without = set(found.unlimited)
    simulated = found.simulated
    units = {
        str(column.get("name")): str(column.get("unit") or "")
        for column in record.get("columns") or ()
        if isinstance(column, Mapping)
    }
    labels = column_labels(
        record.get("columns") or (),
        lambda: manifest_labels(context, record) if context else {},
    )
    parameters = []
    for item in record.get("parameters") or ():
        if isinstance(item, Mapping) and "name" in item:
            by_sample = item.get("by_sample")
            written = _value_and_unit(item.get("value"), item.get("unit"), by_sample)
            parameters.append(
                {
                    "name": str(item["name"]),
                    "label": str(item["name"]),
                    "value": item.get("value"),
                    "unit": str(item.get("unit") or ""),
                    "text": _shown(item.get("value"), item.get("unit"), by_sample),
                    # what the card writes: the value and, apart, its unit
                    "shown": written["value"] or DASH,
                    "shownUnit": written["unit"] if written["value"] else "",
                    **({"boolean": True} if written.get("boolean") else {}),
                }
            )
    plots = []
    for plot in record.get("plots") or ():
        spec = plot_spec(plot)
        if spec is None:
            continue
        if isinstance(spec, MapSpec):
            names, by = [spec.x, spec.y, spec.z], None
        else:
            by = spec.by
            names = [spec.x, *spec.ys, *spec.options.y2, *([by] if by else [])]
        if spec.leg:
            names.append(spec.leg)
        plots.append(
            {
                "spec": spec,
                "units": units,
                "labels": labels,  # as recorded: a text or one per language
                "columns": {
                    name: _values(table, name)
                    if name in (by, spec.leg)
                    else _numbers(table, name)
                    for name in dict.fromkeys(names)
                    if name in table.column_names
                },
            }
        )
    error = _first_line(str(record.get("error") or ""))
    # why it failed, said from the catalog (a record without a code, or with one the catalog lacks,
    # shows `error`)
    facts = record.get("error_facts")
    reason = said(
        Problem(
            str(record.get("error_code") or ""),
            facts if isinstance(facts, dict) else {},
        )
    )
    not_safe = list(found.not_safe)
    safe = found.safe
    shown = [_log_line(line) for line in lines]
    opened = {
        "folder": str(folder),
        "folderName": folder.name,
        "title": experiment.get("name")
        or "",  # as written: `Runs` gives it in the app's language
        # what `Experiments.offers` calls the experiment, to look its declared labels up ("" when not recorded)
        "ref": f"{experiment['plugin']}:{experiment['entry']}"
        if experiment.get("plugin") and experiment.get("entry")
        else "",
        "name": str(record.get("name") or ""),
        "nameParts": name_parts_of(record),  # `Runs` words it in the app's language
        "sample": str(record.get("sample") or ""),
        "notes": str(record.get("notes") or ""),
        "when": started,
        "outcome": outcome_of(state),
        "tags": _tags(safe, not_safe, simulated, without),
        "points": table.num_rows,
        "duration": _duration_text(seconds),
        "safe": safe if isinstance(safe, bool) else None,
        "notSafe": not_safe,
        "notSafeWhy": _not_safe_why(not_safe, lines),
        "error": error,
        "errorDetail": _error_details(
            str(record.get("error") or ""), lines, bool(reason)
        )
        if error
        else "",
        "reason": reason,
        # the error is the plugin's own text (its log line says so), not the core's: set only then
        **(
            {"errorByPlugin": True}
            if any(
                line.get("level") == "error"
                and line.get("source") == "experiment"
                and line.get("message") == str(record.get("error") or "")
                for line in lines
            )
            else {}
        ),
        "parameters": parameters,
        "kind": found.kind,
        "roles": _roles(record, without),
        "inputs": _inputs_of(folder, record, within, trash),
        "exports": _exports_of(folder),
        "interrupted": stored.interrupted_now or state == "interrupted",
    }
    parameters = declared_parameters(found.made_by, plugins)
    return {
        "opened": opened,
        "record": record,
        "declared": parameters if found.kind == "analysis" else [],
        "choices": _choice_labels_of(parameters),
        "plots": plots,
        "log": shown,
        "analyses": _analyses_of(folder, within),
        "completed": stored.interrupted_now,
    }
