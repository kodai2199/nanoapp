"""The runs bridge: the runs of the open project, one of them opened, and what can be done with them.

The list, an opened run and the exports are read and written off the window's thread, in jobs; what a
job holds is plain data, never this bridge or any QObject (a PySide wrapper dropped on a thread would be
destroyed there). The weak `_Notifier` is the only way back, as in the Bench bridge.
"""

from __future__ import annotations

import logging
import math
import re
import threading
import weakref
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from nanoapp_core import analyses as core_analyses
from nanoapp_core import export as core_export
from nanoapp_core import plugins as core_plugins
from nanoapp_core import tidy
from nanoapp_core.datafolder import (
    DataFolder,
    RunSummary,
    User,
    is_run,
    name_parts_of,
    set_notes,
)
from nanoapp_core.names import folder_name, natural_key
from nanoapp_core.record import (
    RUN_FILE,
    BenchSnapshot,
    Inputs,
    RecordFormatError,
    read_json,
    read_record,
)
from nanoapp_core.table import StoredRun, open_run
from PySide6.QtCore import Property, QObject, Qt, Signal, Slot

from nanoapp.bridges import trash as system_trash
from nanoapp.bridges._text import analysis_name, every_text, group_name, in_language
from nanoapp.bridges.base import Bridge, action, one_line, refusal, state
from nanoapp.bridges.context import AnyFolder, AppContext
from nanoapp.bridges.finder import fold
from nanoapp.bridges.labels import (
    column_labels,
    declared_parameters,
    manifest_labels,
    plugin_folders_of,
)
from nanoapp.bridges.shell import Shell
from nanoapp.bridges.users import show_folder
from nanoapp.formatting import DASH, quantity
from nanoapp.plot import BuiltPlot, MapSpec, plot_spec

log = logging.getLogger("nanoapp.runs")

# How a record's state shows in the list; a state not named here counts as failed.
ENDINGS = {
    "done": "done",
    "aborted": "stopped",
    "failed": "failed",
    "interrupted": "interrupted",
    "running": "running",
}
EXPORT_KINDS = ("csv", "feather", "png")
LIST_KINDS = ("csv", "feather")
JOIN_WAIT = 5.0  # seconds a closing app waits for a job
LOG_TAIL = 5  # log lines the error's details end with
SCOPES = ("project", "all")
LATEST = 3  # the runs the Overview shows
# Words of the filter's haystack: split on spaces and on these.
_WORD = re.compile(r"[\s=,;:()\[\]]+")
# How the core's refusals of a change (`tidy.Refused.code`) are told here; any other code is kept.
_CODES = {
    "in-run": "in-run",
    "not-a-run": "not-found",
    "unreadable": "unreadable",
    "invalid-name": "invalid",
    "os": "os-error",
}


# `_Job`, `_Notifier`, `_Relay`, `_nothing`, `_one_line` and `_write_code` stay for the Compare
# bridge, which has not moved onto the kit yet; Runs itself uses none of them.
def _nothing(*args: Any) -> None:
    """What a job holds once it ended, and a relay once released: no closure, no bridge."""


def _one_line(text: object) -> str:
    return " ".join(str(text).split())


class _Job:
    """One thing the bridge does off the GUI thread; its result is plain data."""

    def __init__(self, kind: str, epoch: int, token: int, work: Callable[[], Any]):
        self.kind = kind
        self.epoch = epoch
        self.token = token
        self.work: Callable[[], Any] = work
        self.outcome: Any = None
        self.error: BaseException | None = None
        self.busy: frozenset[Path] = frozenset()  # run folders it reads or writes
        self.on_done: Callable[[_Job], None] = _nothing
        self.thread = threading.Thread(
            target=self.run, name=f"nanoapp-runs-{kind}", daemon=True
        )

    def run(self) -> None:
        try:
            self.outcome = self.work()
        except BaseException as error:  # reported on the GUI thread
            self.error = error
        finally:
            self.work = (
                _nothing  # the thread must not keep what the work captured alive
            )
            on_done, self.on_done = self.on_done, _nothing
            on_done(self)


class _Notifier:
    """What the jobs hold: a way to the GUI thread that never owns the bridge, only the relay, weakly."""

    def __init__(self, relay: _Relay) -> None:
        self._relay = weakref.ref(relay)

    def finished(self, job: _Job) -> None:
        relay = self._relay()
        if relay is None:
            return
        try:
            relay.finished.emit(job)
        except RuntimeError:  # the bridge is gone
            pass


class _Relay(QObject):
    """Carries the end of a job to the GUI thread (a queued signal)."""

    finished = Signal(object)

    def __init__(self, on_job: Callable[[_Job], None], parent: QObject) -> None:
        super().__init__(parent)
        self._on_job = on_job
        self.finished.connect(self._job, Qt.ConnectionType.QueuedConnection)

    @Slot(object)
    def _job(self, job: Any) -> None:
        self._on_job(job)


# What the jobs do. Plain functions on plain data; tests hold one back to hold a job.


def _resolved(folder: Path) -> Path:
    try:
        return folder.resolve()
    except OSError:
        return folder


def _is_active(folder: Path, active: Collection[Path]) -> bool:
    return bool(active) and _resolved(folder) in active


def _value_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return format(value, ".10g")
    return str(value)


def _typed(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _with_unit(value: object, unit: object) -> str:
    if value is None:  # no value: a dash alone, never a unit after it
        return DASH
    if _typed(value):  # an SI prefix, every digit (volts stay plain)
        return quantity(value, str(unit or ""))
    return f"{_value_text(value)} {unit}".strip() if unit else _value_text(value)


def _by_sample_text(by_sample: object, unit: object) -> str:
    """What each sample had, where the samples differed: ``S1: 1 m · S2: 2 m``."""
    if not isinstance(by_sample, Mapping):
        return ""
    return " \u00b7 ".join(
        f"{sample}: {_with_unit(value, unit)}"
        for sample, value in sorted(
            by_sample.items(), key=lambda one: natural_key(str(one[0]))
        )
    )


def _shown(value: object, unit: object, by_sample: object = None) -> str:
    """A parameter as one text: its value and unit, or (no value, but each sample's) theirs."""
    if value is None and by_sample:
        return _by_sample_text(by_sample, unit)
    return _with_unit(value, unit)


def _value_and_unit(value: object, unit: object, by_sample: object = None) -> dict:
    """The value's text and its unit, apart (a sample's values carry theirs: unit empty)."""
    if value is None and by_sample:
        return {"value": _by_sample_text(by_sample, unit), "unit": ""}
    if value is None:  # no value: a dash alone, the unit is not shown after it
        return {"value": DASH, "unit": ""}
    if isinstance(value, bool):  # the screen says it as yes or no, in its language
        return {"value": _value_text(value), "unit": "", "boolean": True}
    if _typed(value):
        text = quantity(value, str(unit or ""))
        number, gap, shown = text.rpartition(" ")
        return (
            {"value": number, "unit": shown}
            if gap and unit
            else {"value": text, "unit": ""}
        )
    return {"value": _value_text(value), "unit": unit or ""}


def _duration_text(seconds: float | None) -> str:
    if seconds is None:
        return ""
    hours, rest = divmod(int(round(seconds)), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def _tags(
    safe: object, not_safe: object, simulated: bool, no_limits: object
) -> list[str]:
    tags = []
    if safe is False or not_safe:
        tags.append("not-safe")
    if simulated:
        tags.append("simulated")
    if no_limits:
        tags.append("no-limits")
    return tags


def _first_line(text: str) -> str:
    stripped = text.strip()
    return stripped.splitlines()[0] if stripped else ""


def _local(stamp: str) -> str:
    try:
        return datetime.fromisoformat(stamp).astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return ""


def _declared_labels(
    offers: Collection[Mapping[str, Any]],
) -> dict[str, dict[str, str]]:
    """The declared parameter labels of each experiment (`Experiments.offers`): its name in the
    app's language -> {parameter name: label in that language}."""
    return {
        _label_key("experiment", str(offer.get("name"))): {
            str(item["name"]): str(item["label"])
            for item in offer.get("parameters") or ()
            if item.get("name") and item.get("label")
        }
        for offer in offers
    }


def _label_key(kind: str, name: str) -> str:
    """Where `declared` holds the labels of an experiment or of an analysis (both are told by
    their names, which may agree)."""
    return f"{kind}:{name}"


def _entry_specs(
    folders: Sequence[Path],
) -> list[tuple[str, Any, list[Mapping[str, Any]]]]:
    """The experiments and analyses plugins offer, each (kind, name as declared, declared
    parameters): what words the parameters of a run or an analysis result."""
    return [
        (entry.kind, entry.spec.name, list(entry.spec.parameters))
        for plugin in core_plugins.find(folders)
        for entry in plugin.entries
        if entry.kind in ("experiment", "analysis")
    ]


def _analysis_labels(
    specs: Collection[tuple[str, Any, Sequence[Mapping[str, Any]]]], language: str
) -> dict[str, dict[str, str]]:
    """`_declared_labels` for the analyses of `specs` (`_entry_specs`), in `language`."""
    return {
        _label_key("analysis", in_language(name, language)): {
            str(item["name"]): in_language(item.get("label"), language)
            for item in parameters
            if item.get("name") and item.get("label")
        }
        for kind, name, parameters in specs
        if kind == "analysis"
    }


# the choice labels of each experiment or analysis: its key in `declared` -> parameter name ->
# the labels of its values as declared (one per language)
Choices = Mapping[str, Mapping[str, Mapping[str, object]]]


def _choice_words(
    specs: Collection[tuple[str, Any, Sequence[Mapping[str, Any]]]], language: str
) -> dict[str, dict[str, Mapping[str, object]]]:
    """The declared labels of the values of choice parameters, of each entry of `specs`."""
    return {
        _label_key(kind, in_language(name, language)): {
            str(item["name"]): item["choice_labels"]
            for item in parameters
            if item.get("name") and isinstance(item.get("choice_labels"), Mapping)
        }
        for kind, name, parameters in specs
    }


def _choice_label(given: object, value: object, language: str) -> str:
    """The label in `language` that `given` (a parameter's `choice_labels`) has for `value`;
    empty when it has none (the value then shows as recorded)."""
    if not isinstance(given, Mapping) or value is None:
        return ""
    return in_language(given.get(_value_text(value)), language)


def _choice_texts(given: object, value: object) -> list[str]:
    """The labels of `value` in each language (what the filter looks in)."""
    if not isinstance(given, Mapping) or value is None:
        return []
    return every_text(given.get(_value_text(value), ""))


def _labelled(label: str) -> dict[str, str]:
    """The value and unit of a choice that has a label: the label alone."""
    return {"value": label, "unit": ""} if label else {}


def _entry_ref(record: Mapping[str, Any]) -> str | None:
    """The experiment entry a run's record names, or None."""
    ref = read_record(record).made_by.get("entry")
    return ref if isinstance(ref, str) and ref else None


def _labels_of(summary: RunSummary, language: str) -> str:
    """The key of `summary`'s labels in `declared`."""
    return _label_key(summary.kind, in_language(summary.experiment, language))


def _going(rows: Sequence[Mapping[str, Any]]) -> set[Path]:
    """The folders of the rows that say a run goes (their record said so, and it was active)."""
    return {
        _resolved(Path(row["folder"])) for row in rows if row["ending"] == "running"
    }


def _row(
    summary: RunSummary,
    active: Collection[Path],
    language: str,
    declared: Mapping[str, Mapping[str, str]] = {},
    choices: Choices = {},
) -> dict[str, Any]:
    """The list row of one run; its parameters carry the experiment's declared labels
    (`declared`, see `_declared_labels`) when the experiment is found, else their names."""
    state = summary.state
    if state == "running" and not _is_active(summary.folder, active):
        ending = "interrupted"  # left running by an app that ended: the core completes it on opening
    else:
        ending = ENDINGS.get(state, "failed")
    labels = declared.get(_labels_of(summary, language)) or {}
    words = choices.get(_labels_of(summary, language)) or {}
    listed = {name: (name, value, unit) for name, value, unit in summary.parameters}
    chosen = [listed[name] for name in summary.in_name if name in listed]
    chosen = chosen or list(summary.parameters[:2])
    return {
        "folder": str(summary.folder),
        "project": summary.folder.parent.name,
        "when": summary.started,
        "experiment": in_language(summary.experiment, language),
        "kind": summary.kind,  # "experiment", or "analysis" (the list marks it)
        "name": analysis_name(summary.name, summary.name_parts, language),
        "sample": summary.sample,
        "parameters": ", ".join(
            f"{labels.get(name, name)} = {_choice_label(words.get(name), value, language) or _shown(value, unit, summary.by_sample.get(name))}"
            for name, value, unit in chosen
        ),
        # every value, as texts, for the list's compact summary (the screen puts the labels to them)
        "values": [
            {
                "name": name,
                **({"label": labels[name]} if name in labels else {}),
                **_value_and_unit(value, unit, summary.by_sample.get(name)),
                **_labelled(_choice_label(words.get(name), value, language)),
            }
            for name, value, unit in summary.parameters
        ],
        "points": summary.points,
        "duration": _duration_text(summary.duration),
        "ending": ending,
        "tags": _tags(
            summary.safe, summary.not_safe, summary.simulated, summary.no_limits
        ),
        "notes": _first_line(summary.notes),
        "notesAll": summary.notes,  # whole of them, for Edit details from the list
    }


def _words(text: str) -> list[str]:
    """The words of `text`, folded (case and accents ignored, as the finder does): split
    on white space and on ``= , ; : ( ) [ ]``."""
    return [word for word in _WORD.split(fold(text)) if word]


def _haystack(
    summary: RunSummary,
    language: str,
    declared: Mapping[str, Mapping[str, str]],
    choices: Choices = {},
) -> tuple[str, ...]:
    """The words the filter looks in: name, sample, experiment, notes, time (stored and
    local), project and each parameter (declared label, name, value, value with unit)."""
    labels = declared.get(_labels_of(summary, language)) or {}
    words = choices.get(_labels_of(summary, language)) or {}
    texts = [
        summary.name,
        analysis_name(summary.name, summary.name_parts, language),
        # the analysis, in each language
        *every_text(summary.name_parts.get("name", "")),
        summary.sample,
        *every_text(summary.experiment),
        summary.notes,
        summary.started,
        _local(summary.started),
        summary.folder.parent.name,
    ]
    for name, value, unit in summary.parameters:
        texts += [
            labels.get(name, ""),
            name,
            _value_text(value),
            _shown(value, unit, summary.by_sample.get(name)),
            *_choice_texts(words.get(name), value),
        ]
    return tuple(dict.fromkeys(_words("\n".join(texts))))


def _read_list(
    data_folder: DataFolder,
    folder: Path,
    active: Collection[Path],
    language: str,
    declared: Mapping[str, Mapping[str, str]],
    user: User | None = None,
    plugins: Sequence[Path] = (),
) -> tuple[
    list[RunSummary],
    list[dict[str, Any]],
    list[tuple[str, ...]],
    dict[str, str],
    list[tuple[Any, list[Mapping[str, Any]]]],
]:
    """The runs directly in `folder`, newest first (with `user`: every run of every project
    of that user): summaries, rows and filter words, and the analyses the `plugins` offer
    (their parameters' labels word the rows of analysis results)."""
    specs = _entry_specs(plugins) if plugins else []
    choices = _choice_words(specs, language)
    declared = {**declared, **_analysis_labels(specs, language)}
    if user is None:
        summaries = data_folder.runs(folder, below=False)
    else:
        summaries = [summary for _, summary in tidy.user_runs(data_folder, user)]
    return (
        summaries,
        [_row(summary, active, language, declared, choices) for summary in summaries],
        [_haystack(summary, language, declared, choices) for summary in summaries],
        _refs_of(summaries, folder),
        specs,
    )


def _refs_of(summaries: list[RunSummary], project: Path) -> dict[str, str]:
    """The experiment entry each run of another project names (folder -> entry; an analysis
    result names none: it is used on the runs it read): what
    `useBlocked` answers from, without a read on the GUI thread."""
    return {
        str(summary.folder): summary.entry
        for summary in summaries
        if summary.entry
        and summary.kind != "analysis"
        and summary.folder.parent != project
    }


def _read_record(path: Path) -> dict[str, Any] | None:
    """A run's record, None when `path` is no run (any more)."""
    return read_record(read_json(path / RUN_FILE)).raw if is_run(path) else None


def _bench_of(record: Mapping[str, Any]) -> BenchSnapshot:
    """The bench a run's record says it ran on (empty for a record that has none)."""
    source = read_record(record).source
    return source if isinstance(source, BenchSnapshot) else BenchSnapshot()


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
            "ending": ENDINGS.get(summary.state, "failed"),
        }
        for summary in core_analyses.analyses_of(folder, within=within)
    ]


def _plot_spec(plot: object) -> tuple[str, str, bool] | None:
    """A declared plot as (x column, y column, log y): a pair or a mapping; None if neither."""
    if isinstance(plot, Mapping):
        x, y, log_y = plot.get("x"), plot.get("y"), bool(plot.get("log_y"))
    elif isinstance(plot, (list, tuple)) and len(plot) == 2:
        (x, y), log_y = plot, False
    else:
        return None
    return (x, y, log_y) if isinstance(x, str) and isinstance(y, str) else None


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
_LIMIT_UNITS = {"max_voltage": "V", "max_step": "V", "step_delay": "s"}


def _limit_items(limits: object, units: object = None) -> list[dict[str, str]]:
    """A role's limits as the bench words them: name, value text, unit (the record's own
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
    bench = _bench_of(record)
    instruments = {
        item.get("name"): item
        for item in bench.instruments
        if isinstance(item, Mapping)
    }
    found = []
    for role in bench.roles:
        if not isinstance(role, Mapping):
            continue
        argument, name, channel = (
            role.get("name"),
            role.get("instrument"),
            role.get("channel"),
        )
        item = instruments.get(name) or {}
        limits = item.get("limits") if isinstance(item.get("limits"), Mapping) else {}
        found.append(
            {
                "role": str(argument or ""),
                "instrument": str(name or ""),
                "channel": "" if channel is None else str(channel),
                "limits": _limits_text(limits.get(argument)),
                "limitItems": _limit_items(
                    limits.get(argument), role.get("limit_units")
                ),
                "simulated": item.get("simulated") is True,
                "noLimits": name in names_without_limits
                or f"{name}:{channel}" in names_without_limits,
            }
        )
    return found


def _picks_of(record: Mapping[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """The record's roles in the run form's `picks` shape: role -> [{channel, settings,
    atEnd}], a list role's items in order (`sources[0]`, `sources[1]` are `sources`)."""
    found: dict[str, list[dict[str, Any]]] = {}
    for row in _bench_of(record).roles:
        if not isinstance(row, Mapping) or not row.get("name"):
            continue
        owner, channel = row.get("instrument"), row.get("channel")
        if not owner:
            continue
        settings = row.get("settings")
        found.setdefault(str(row["name"]).partition("[")[0], []).append(
            {
                "channel": str(owner) if channel is None else f"{owner}:{channel}",
                "settings": dict(settings) if isinstance(settings, Mapping) else {},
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


def _error_details(error: str, lines: list[dict]) -> str:
    """Where and what, and the last log lines: the text behind "Details"."""
    parts = [error]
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
    parameters: Sequence[Mapping[str, Any]],
) -> dict[str, Mapping[str, object]]:
    """The declared labels of the values of the choice parameters of a run's entry (`name` ->
    `choice_labels`, one text per language): what words a recorded choice on the card."""
    return {
        str(item["name"]): item["choice_labels"]
        for item in parameters
        if item.get("name") and isinstance(item.get("choice_labels"), Mapping)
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
            names = [spec.x, *spec.ys, *([by] if by else [])]
        plots.append(
            {
                "spec": spec,
                "units": units,
                "labels": labels,  # as recorded: a text or one per language
                "columns": {
                    name: _values(table, name) if name == by else _numbers(table, name)
                    for name in dict.fromkeys(names)
                    if name in table.column_names
                },
            }
        )
    error = _first_line(str(record.get("error") or ""))
    not_safe = list(found.not_safe)
    safe = found.safe
    shown = [
        {
            "time": str(line.get("time") or ""),
            "level": str(line.get("level") or "info"),
            "source": str(line.get("source") or ""),
            "text": str(line.get("message") or ""),
            "key": str(line.get("key") or ""),
            "args": dict(args) if isinstance(args := line.get("args"), dict) else {},
        }
        for line in lines
    ]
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
        "ending": ENDINGS.get(state, "failed"),
        "tags": _tags(safe, not_safe, simulated, without),
        "points": table.num_rows,
        "duration": _duration_text(seconds),
        "safe": safe if isinstance(safe, bool) else None,
        "notSafe": not_safe,
        "error": error,
        "errorDetail": _error_details(str(record.get("error") or ""), lines)
        if error
        else "",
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
        "declared": parameters if found.kind == "analysis" else [],
        "choices": _choice_labels_of(parameters),
        "plots": plots,
        "log": shown,
        "analyses": _analyses_of(folder, within),
        "completed": stored.interrupted_now,
    }


def _write_export(folder: Path, kind: str) -> list[str]:
    """Export the run into its `exports/` folder; the files written."""
    stored = open_run(folder)
    return [str(path) for path in core_export.export(stored, [kind])]


def _write_notes(folder: Path, text: str, active: Collection[Path]) -> tuple[Path, str]:
    """Write the notes into the run's record (the core's `set_notes`): the folder and the text."""
    set_notes(folder, text, active=active)
    return folder, text


def _move_to_trash(folder: Path) -> tuple[bool, str]:
    """Move the run's folder to the system's trash: `(moved, why not)`."""
    return system_trash.move_to_trash(folder)


def _trash_all(paths: list[Path]) -> list[tuple[Path, bool, str]]:
    """Move each run's folder to the system's trash; stop at the first that cannot be:
    `(folder, moved, why not)` for each tried."""
    tried: list[tuple[Path, bool, str]] = []
    for path in paths:
        moved, why = _move_to_trash(path)
        tried.append((path, moved, why))
        if not moved:
            break
    return tried


def _write_list(rows: list[dict[str, Any]], path: Path, kind: str) -> str:
    return str(core_export.export_run_list(rows, path, kind))


def _write_code(error: BaseException) -> str:
    if isinstance(error, PermissionError):
        return "not-writable"
    if isinstance(error, OSError):
        return "os-error"
    return "invalid" if isinstance(error, ValueError) else "internal"


def _code_of(error: BaseException) -> str:
    if isinstance(error, RecordFormatError):
        return "other-format"
    if isinstance(error, FileNotFoundError):
        return "not-found"
    return "unreadable"


class Runs(Bridge):
    """The runs of the open project (or of every project of the user) and the one opened.

    ``rows`` (maps: folder, project, when, experiment, name, sample, parameters, values, points,
    duration, ending, tags, notes), ``filter`` (every word is the start of a word of a row's texts),
    ``scope`` (``project``, the default, or ``all``: every run of the user; kept while the app
    runs), ``selection`` (the folders chosen in the list, in the order shown), ``total``,
    ``loading``, ``opened`` (a map, ``{}`` when none; ``project`` and ``here``: the run is in the
    open project), ``plots`` (``{title, feed, logY}``) and ``log`` follow the project the Shell
    has open. A slot that does not do what it was asked says ``refused(action, code, detail)``; one
    that did says ``done(action, detail)`` (``edit``: the run's new folder; ``move``: the count,
    a tab and the project; ``trash``: the folder, or the count after ``trashMany``).

    Codes: ``not-found``, ``in-run``, ``unreadable``, ``other-format``, ``not-writable``,
    ``os-error``, ``no-trash``, ``busy`` (a run being written: an export, its notes),
    ``invalid``, ``internal``; from tidying a run or moving runs:
    ``same-project`` (the run is already there), ``not-a-project``, ``exists`` (a project of that
    name, ignoring case), ``empty-name``, ``separator`` (a slash or backslash in a project name)
    and ``not-here`` (``useParameters`` of a run of another project whose experiment this project
    does not offer). ``no-inputs`` (``useParameters`` of an analysis result whose input run is gone). The core's own codes map: ``not-a-run`` to ``not-found``, ``invalid-name`` to
    ``invalid``, ``os`` to ``os-error``.
    """

    filterChanged = Signal()
    scopeChanged = Signal()
    done = Signal(str, str)  # action, detail
    # experiment, parameters, sample, and the record's picks: role -> [{channel, settings,
    # atEnd}] ({} for a record without any)
    parametersWanted = Signal(str, "QVariantMap", str, "QVariantMap")
    # an analysis result's analysis (ref), the folders of the runs it read and its parameters:
    # the Analyse form asks for them
    analysisWanted = Signal(str, "QVariantList", "QVariantMap")

    rows = state("QVariantList", [])
    latest = state("QVariantList", [])
    runCount = state(int, 0)
    selection = state("QVariantList", [])
    total = state(int, 0)
    loading = state(bool, False)
    opened = state("QVariantMap", {})
    plots = state("QVariantList", [])
    log = state("QVariantList", [])

    def __init__(
        self, context: AppContext, shell: Shell, parent: QObject | None = None
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._experiments: Any = None  # where the declared labels come from, once wired
        self._project_folder: Path | None = None
        self._summaries: list[RunSummary] = []
        self._all: list[dict[str, Any]] = []
        self._refs: dict[str, str] = {}  # folder -> entry, runs of other projects
        self._haystacks: list[str] = []
        self._shown: list[int] = []
        self._latest_summaries: list[RunSummary] = []
        # the folders whose record said "running" while the app knew the run went, in the list
        # and in the latest runs, as they were read: until they are read again, rows made from
        # them (a rebuild) go on saying "running" (the run may be over by then, and only the
        # record says how: it never reads "interrupted")
        self._going_listed: set[Path] = set()
        self._going_latest: set[Path] = set()
        self._filter = ""
        self._scope = "project"
        self._anchor: str | None = None
        self._opened_name = ""  # the opened run's name as recorded, and its parts
        self._opened_name_parts: Mapping[str, object] = {}
        self._opened_title: object = ""  # the experiment's name as the record has it
        self._opened_parameters: list[dict[str, Any]] = []  # as read: label = name
        self._offered_specs: list[tuple[Any, list[Mapping[str, Any]]]] = []
        self._opened_choices: dict[str, Mapping[str, object]] = {}
        # the language switches so far: a read begun before one is stale
        self._relabels = 0
        self._opened_declared: list[Mapping[str, Any]] = []  # of an analysis result
        self._opened_analyses: list[
            dict[str, Any]
        ] = []  # the analyses of the opened run, as read
        self._opened_folder: Path | None = None
        self._opening: Path | None = None  # the run an open job in flight reads
        self._plots: list[BuiltPlot] = []
        self._writing: dict[
            str, frozenset[Path]
        ] = {}  # launch key -> run folders it reads or writes
        self._shut = False
        shell.projectChanged.connect(self._sync)
        shell.userChanged.connect(self._sync)
        shell.sectionChanged.connect(self._section_changed)
        self._sync()

    # Properties.

    def _get_filter(self) -> str:
        return self._filter

    def _set_filter(self, text: str) -> None:
        if text != self._filter:
            self._filter = text
            self._apply_filter()
            self.filterChanged.emit()

    def _get_scope(self) -> str:
        return self._scope

    def _set_scope(self, scope: str) -> None:
        if scope not in SCOPES:
            self.refused.emit("scope", "invalid", one_line(scope))
            return
        if scope != self._scope:
            self._scope = scope
            # at once, not when the list comes: the selection was made on another list
            if scope == "all":
                self.clearSelection()
            else:
                self._drop_rows(self._other_projects())
            self.scopeChanged.emit()
            self.reload()

    def _other_projects(self) -> list[Path]:
        """The folders of the listed runs that are not in the open project."""
        return [
            summary.folder
            for summary in self._summaries
            if summary.folder.parent != self._project_folder
        ]

    filter = Property(str, _get_filter, _set_filter, notify=filterChanged)
    scope = Property(str, _get_scope, _set_scope, notify=scopeChanged)

    # Following the shell.

    def _sync(self) -> None:
        """The project the shell has open changed (or the user): forget the old one, read the new one."""
        user = self._shell.current_user()
        project = self._shell.project
        folder = user.folder / project if user is not None and project else None
        if folder == self._project_folder:
            return
        self._project_folder = folder
        # what jobs bring for the old project is dropped, but a write's end is always told
        self.drop_launches(
            "list",
            "latest",
            "open",
            "useParameters",
            *(key for key in self._writing if key.startswith(("setNotes:", "trash:"))),
        )
        if self._scope == "project":
            self.selection = []
        self._clear_opened()
        self._place_opened()
        if folder is None:
            self._set_list([], [], [])
            self._set_latest([])
            self.assign(runCount=0, loading=False)
        else:
            self._load()
            self._load_latest()

    def _place_opened(self) -> None:
        """The opened run is, or is not, in the open project now."""
        if not self.opened or self._opened_folder is None:
            return
        place = self._place(self._opened_folder)
        if any(self.opened.get(key) != value for key, value in place.items()):
            self.opened = {**self.opened, **place}

    def _section_changed(self) -> None:
        if self._shell.section == "runs":
            self.reload()

    # The list.

    def _active(self) -> Collection[Path]:
        found = self._context.active_runs()
        if isinstance(found, AnyFolder):
            return found
        return {_resolved(Path(one)) for one in found}

    def _active_read(self, going: set[Path]) -> Collection[Path]:
        """`_active` and the runs read as going (`going`): what to say of a record read before."""
        active = self._active()
        if isinstance(active, AnyFolder) or not going:
            return active
        return {*active, *going}

    def _launch(
        self,
        key: str,
        work: Callable[[], Any],
        done: Callable[[Any], None],
        failed: Callable[[BaseException], None],
        busy: Collection[Path] = (),
    ) -> None:
        """`launch`, remembering the run folders it reads or writes while it flies."""
        self._writing[key] = frozenset(busy)
        self.launch(key, work, done, failed)

    def _told(
        self, action: str, code: Callable[[BaseException], str] | None = None
    ) -> Callable[[BaseException], None]:
        """What a launch does with its error: `refused(action, code, sentence)`, the code from
        `code` or the kit's (a write's: not-writable, os-error, invalid, internal)."""

        def tell(error: BaseException) -> None:
            found = code(error) if code else refusal(error, (), action)[0]
            self.refused.emit(action, found, one_line(error))

        return tell

    def _load(self) -> None:
        folder = self._project_folder
        if folder is None or self._shut:
            return
        data_folder = self._context.data_folder
        active, language = self._active(), self._context.language
        user = self._shell.current_user() if self._scope == "all" else None
        self.loading = True
        declared = self._declared()
        plugins = self._plugin_folders()  # read here: the job holds no QObject
        self._launch(
            "list",
            lambda: _read_list(
                data_folder,
                folder,
                active,
                language,
                declared,
                user,
                plugins,
            ),
            lambda outcome, epoch=self._relabels: self._listed(outcome, epoch),
            self._list_failed,
        )

    def _busy(self) -> set[Path]:
        """The run folders a job reads or writes now (an export, the notes)."""
        self._writing = {
            key: paths for key, paths in self._writing.items() if self.launching(key)
        }
        return {path for paths in self._writing.values() for path in paths}

    def _refuse_busy(self, action: str, paths: Collection[Path]) -> bool:
        """Refuse (``busy``) and say so when a run in `paths` is being written."""
        busy = self._busy()
        for path in paths:
            if path in busy:
                self.refused.emit(action, "busy", str(path))
                return True
        return False

    def _load_latest(self) -> None:
        """The project's newest runs again, whatever the list's scope: its own job."""
        folder = self._project_folder
        if folder is None or self._shut:
            return
        data_folder = self._context.data_folder

        def read() -> tuple[int, list[RunSummary]]:
            found = data_folder.runs(folder, below=False)
            return len(found), found[:LATEST]

        self._launch("latest", read, self._latest_read, lambda error: None)

    def _set_latest(self, summaries: list[RunSummary], read: bool = False) -> None:
        """Keep the newest runs and their rows (in the app's language, declared labels known).
        `read`: they were just read, not kept from before."""
        self._latest_summaries = summaries
        active = self._active_read(set() if read else self._going_latest)
        rows = [
            _row(
                summary,
                active,
                self._context.language,
                self._declared(),
                self._choices(),
            )
            for summary in summaries
        ]
        if read:
            self._going_latest = _going(rows)
        self.latest = rows

    @Slot()
    def reload(self) -> None:
        """Read the runs of the open project again, off the window's thread."""
        if self._project_folder is None:
            return
        self._load()
        self._load_latest()

    def _set_list(
        self,
        summaries: list[RunSummary],
        rows: list[dict],
        haystacks: list[tuple[str, ...]],
    ) -> None:
        self._summaries, self._all, self._haystacks = summaries, rows, haystacks
        self._going_listed = _going(rows)
        self._apply_filter(force=True)
        self.total = len(rows)

    def _apply_filter(self, force: bool = False) -> None:
        """Keep the rows in which every word of the filter starts a word (case ignored)."""
        words = _words(self._filter)
        if words:
            shown = [
                index
                for index, have in enumerate(self._haystacks)
                if all(any(one.startswith(word) for one in have) for word in words)
            ]
        else:
            shown = list(range(len(self._all)))
        if force or shown != self._shown:
            self._shown = shown
            self.rows = [self._all[index] for index in shown]
        self._prune_selection()

    # Selection (folders, in the order shown).

    def _prune_selection(self) -> None:
        shown = {row["folder"] for row in self.rows}
        self.selection = [one for one in self.selection if one in shown]
        if self._anchor not in shown:
            self._anchor = None

    def _in_order(self, chosen: Collection[str]) -> list[str]:
        return [row["folder"] for row in self.rows if row["folder"] in chosen]

    def _is_shown(self, folder: str) -> bool:
        return any(row["folder"] == folder for row in self.rows)

    @Slot(str)
    def select(self, folder: str) -> None:
        """Select just this run (and make it the anchor of ``extendTo``)."""
        if self._is_shown(folder):
            self._anchor = folder
            self.selection = [folder]

    @Slot(str)
    def toggle(self, folder: str) -> None:
        """Add the run to the selection, or take it out."""
        if not self._is_shown(folder):
            return
        chosen = set(self.selection)
        chosen.symmetric_difference_update({folder})
        self._anchor = folder
        self.selection = self._in_order(chosen)

    @Slot(str)
    def extendTo(self, folder: str) -> None:
        """Select every run shown from the anchor to this one, replacing the selection."""
        shown = [row["folder"] for row in self.rows]
        if folder not in shown:
            return
        if self._anchor is None or self._anchor not in shown:
            self.select(folder)
            return
        first, last = sorted((shown.index(self._anchor), shown.index(folder)))
        self.selection = shown[first : last + 1]

    @Slot()
    def selectAll(self) -> None:
        """Select every run shown."""
        self.selection = [row["folder"] for row in self.rows]

    @Slot()
    def clearSelection(self) -> None:
        """Select nothing."""
        self._anchor = None
        self.selection = []

    def _latest_read(self, outcome: tuple[int, list[RunSummary]]) -> None:
        count, summaries = outcome
        self.runCount = count
        self._set_latest(summaries, read=True)

    def _listed(self, outcome: Any, epoch: int) -> None:
        """The list read ended. A language switch since it began (`epoch`) leaves its rows worded
        for the language it began in, and its plurals from whichever translator the worker met:
        they are worded again here, on the window thread, in the language of now."""
        self.loading = False
        summaries, rows, haystacks, self._refs, self._offered_specs = outcome
        self._set_list(summaries, rows, haystacks)
        self._set_latest(self._latest_summaries)  # with the analyses' labels, now known
        if epoch != self._relabels:
            self._rebuild_rows()

    def _list_failed(self, error: BaseException) -> None:
        self.loading = False
        self._refs = {}
        self._set_list([], [], [])
        self.refused.emit("reload", _code_of(error), one_line(error))

    # One run.

    def _run_folder(self, text: str) -> Path | None:
        """The folder of the run named by `text`: directly in the open project, or (scope
        ``all``) directly in any project of the user; or None."""
        folder = self._run_place(text)
        return folder if folder is not None and is_run(folder) else None

    def _run_place(self, text: str) -> Path | None:
        """`_run_folder` for where `text` may name a run, not asking the disk whether it is one."""
        project = self._project_folder
        if project is None or not text:
            return None
        folder = Path(text)
        if folder.parent == project:
            return folder
        user = self._shell.current_user() if self._scope == "all" else None
        if (
            user is not None
            and folder.parent.parent == user.folder
            and not folder.parent.name.startswith(".")
            and folder.parent.name in self._context.data_folder.projects(user)
        ):
            return folder
        return None

    def _list_base(self, project: Path) -> Path:
        """What the folders of an exported list are relative to: the project, or the user's
        folder when the list holds runs of every project."""
        user = self._shell.current_user() if self._scope == "all" else None
        return user.folder if user is not None else project

    def _place(self, folder: Path) -> dict[str, Any]:
        """Where an opened run is: its project's folder name and whether it is the open one."""
        return {
            "project": folder.parent.name,
            "here": folder.parent == self._project_folder,
        }

    @action("open", str)
    def open(self, folder: str) -> None:
        """Read the run in `folder` (its table and log) and show it as `opened`."""
        path = self._run_folder(folder)
        if path is None:
            self.refused.emit("open", "not-found", folder)
            return
        self._start_open(path)

    @action("open", str)
    def openLinked(self, folder: str) -> None:
        """Open a run an opened run points to (an input of an analysis, an analysis of a run): any
        run directly in a project of the user, in or out of the open one."""
        user = self._shell.current_user()
        path = Path(folder) if folder else None
        if (
            user is None
            or path is None
            or path.parent.parent != user.folder
            or path.parent.name.startswith(".")
            or not is_run(path)
        ):
            self.refused.emit("open", "not-found", folder)
            return
        self._start_open(path)

    def _start_open(self, path: Path) -> None:
        active = _is_active(path, self._active())
        user = self._shell.current_user()
        within = user.folder if user is not None else None
        trash = core_analyses.system_trash()
        self._opening = path
        plugins = self._plugin_folders()  # read here: the job holds no QObject
        self._launch(
            "open",
            lambda: _read_opened(path, active, within, trash, plugins, self._context),
            self._open_read,
            self._open_failed,
        )

    def _plugin_folders(self) -> list[Path]:
        return plugin_folders_of(self._context)

    def _shown_parameters(self) -> list[dict[str, Any]]:
        """The opened run's parameters for the card: their labels and groups
        (`_labelled_parameters`), a recorded choice worded as its declared label in the app's
        language."""
        language = self._context.language
        return [
            _worded_choice(item, self._opened_choices.get(item["name"]), language)
            for item in self._labelled_parameters()
        ]

    def _labelled_parameters(self) -> list[dict[str, Any]]:
        """The opened run's parameters; an analysis result's carry the labels and groups the
        analysis declares, in the app's language (an experiment's are labelled by the screen)."""
        language = self._context.language
        specs = {str(spec["name"]): spec for spec in self._opened_declared}
        return [
            {
                **item,
                "label": in_language(specs[item["name"]].get("label"), language)
                or item["name"],
                "group": group_name(specs[item["name"]].get("group")),
            }
            if item["name"] in specs
            else item
            for item in self._opened_parameters
        ]

    def _shown_groups(self) -> dict[str, list[dict[str, Any]]]:
        """`{"groups": ...}` of the opened analysis result's parameters, as its form has them
        (nothing for a run that has none: an experiment's card is flat)."""
        language = self._context.language
        found: dict[str, dict[str, Any]] = {}
        for spec in self._opened_declared:
            name = group_name(spec.get("group"))
            if name and name not in found:
                found[name] = {
                    "name": name,
                    "label": in_language(spec.get("group"), language) or name,
                    "folded": False,
                }
            if name and spec.get("folded") is True:
                found[name]["folded"] = True
        return {"groups": list(found.values())} if found else {}

    def _shown_name(self) -> str:
        """The opened run's name: an analysis result's in the app's language."""
        return analysis_name(
            self._opened_name, self._opened_name_parts, self._context.language
        )

    def _shown_title(self) -> str:
        return in_language(self._opened_title, self._context.language)

    def _shown_analyses(self) -> list[dict[str, Any]]:
        """The analyses that read the opened run, their experiment's name in the app's language."""
        language = self._context.language
        return [
            {
                **{
                    key: value
                    for key, value in item.items()
                    if key not in ("experiment", "nameParts")
                },
                "title": in_language(item["experiment"], language),
                "name": analysis_name(item["name"], item["nameParts"], language),
            }
            for item in self._opened_analyses
        ]

    def declared_from(self, experiments: Any) -> None:
        """Label the parameters of the list with the declared labels of `experiments`'s offers
        (the `Experiments` bridge), now and whenever they change."""
        self._experiments = experiments
        experiments.offersChanged.connect(self._rebuild_rows)

    def _declared(self) -> dict[str, dict[str, str]]:
        offers = self._experiments.offers if self._experiments is not None else []
        return {
            **_declared_labels(offers),
            **_analysis_labels(self._offered_specs, self._context.language),
        }

    def _choices(self) -> dict[str, dict[str, Mapping[str, object]]]:
        """The declared labels of the values of choice parameters, for the app's language."""
        return _choice_words(self._offered_specs, self._context.language)

    def _rebuild_rows(self) -> None:
        """The rows again, in the app's language and with the declared labels known now."""
        active, language = self._active_read(self._going_listed), self._context.language
        declared, choices = self._declared(), self._choices()
        rows = [
            _row(summary, active, language, declared, choices)
            for summary in self._summaries
        ]
        haystacks = [
            _haystack(summary, language, declared, choices)
            for summary in self._summaries
        ]
        self._set_latest(self._latest_summaries)
        if rows != self._all or haystacks != self._haystacks:
            self._all, self._haystacks = rows, haystacks
            self._apply_filter(force=True)

    def relabel(self) -> None:
        """The app's language changed: the list's and the open run's experiment names and the
        plots' column names in it."""
        self._relabels += 1
        if self._plots:
            for built in self._plots:
                built.relabel(self._context.language)
            # the series' labels and the title words follow, in the feeds too
            self.renew("plots", self._entries())
        self._rebuild_rows()
        if self.opened and (
            self.opened.get("name") != self._shown_name()
            or self.opened.get("title") != self._shown_title()
            or self.opened.get("analyses") != self._shown_analyses()
            or self.opened.get("parameters") != self._shown_parameters()
        ):
            self.opened = {
                **self.opened,
                "name": self._shown_name(),
                "title": self._shown_title(),
                "analyses": self._shown_analyses(),
                "parameters": self._shown_parameters(),
                **self._shown_groups(),
            }

    def _open_read(self, found: Any) -> None:
        self._opening = None
        self._drop_plots()
        self._plots = [self._feed(spec) for spec in found["plots"]]
        self._opened_title = found["opened"]["title"]
        self._opened_name = found["opened"]["name"]
        self._opened_name_parts = found["opened"]["nameParts"]
        self._opened_parameters = found["opened"]["parameters"]
        self._opened_declared = found["declared"]
        self._opened_choices = found["choices"]
        self._opened_analyses = found["analyses"]
        self._opened_folder = Path(found["opened"]["folder"])
        self.assign(
            opened={
                **{k: v for k, v in found["opened"].items() if k != "nameParts"},
                "name": self._shown_name(),
                "title": self._shown_title(),
                "analyses": self._shown_analyses(),
                "parameters": self._shown_parameters(),
                **self._shown_groups(),
                **self._place(self._opened_folder),
            },
            plots=self._entries(),
            log=found["log"],
        )
        self.done.emit("open", found["opened"]["folder"])
        if found["completed"]:  # the core completed it: its row is out of date
            self.reload()

    def _feed(self, item: dict[str, Any]) -> BuiltPlot:
        built = BuiltPlot(
            item["spec"], item["labels"], item["units"], self._context.language, self
        )
        built.append_columns(item["columns"])
        built.flush()  # a saved run is drawn at once
        return built

    def _open_failed(self, error: BaseException) -> None:
        self._opening = None
        self.refused.emit("open", _code_of(error), one_line(error))

    def _entries(self) -> list[dict[str, Any]]:
        return [built.entry() for built in self._plots]

    def _drop_plots(self) -> None:
        for built in self._plots:
            built.delete()
        self._plots = []

    def _clear_opened(self) -> None:
        self.drop_launches("open")
        self._opening = None
        if not (self.opened or self._plots or self.log):
            return
        self._opened_folder, self._opened_analyses = None, []
        self._drop_plots()
        self.assign(opened={}, plots=[], log=[])

    @Slot()
    def close(self) -> None:
        """Leave the opened run."""
        self._clear_opened()

    @action("setNotes", str)
    def setNotes(self, text: str) -> None:
        """Write the notes of the opened run, in a job (`done`/`refused` later); the run that is
        going keeps its own (`in-run`)."""
        folder = self._opened_folder
        if folder is None:
            self.refused.emit("setNotes", "not-found", "")
            return
        active = self._active()
        if _is_active(folder, active):
            self.refused.emit("setNotes", "in-run", str(folder))
            return
        self._launch(
            f"setNotes:{folder}",
            lambda: _write_notes(folder, text, active),
            self._notes_written,
            self._told(
                "setNotes",
                lambda error: (
                    "unreadable"
                    if type(error) is ValueError
                    else refusal(error, (), "setNotes")[0]
                ),
            ),
            busy=[folder],
        )

    def _notes_written(self, outcome: tuple[Path, str]) -> None:
        folder, text = outcome
        if self._opened_folder == folder:
            self.opened = {**self.opened, "notes": text}
        active = self._active_read(self._going_listed)
        for index, summary in enumerate(self._summaries):
            if summary.folder == folder:
                changed = replace(summary, notes=text)
                self._summaries[index] = changed
                self._all[index] = _row(
                    changed,
                    active,
                    self._context.language,
                    self._declared(),
                    self._choices(),
                )
                self._haystacks[index] = _haystack(
                    changed, self._context.language, self._declared(), self._choices()
                )
                self._apply_filter(force=True)
                break
        self.reload()  # a list job in flight read the old notes
        self.done.emit("setNotes", str(folder))

    # Exports.

    @action("export", str)
    def export(self, kind: str) -> None:
        """Write the opened run as ``csv``, ``feather`` or ``png`` into its `exports/` folder."""
        folder = self._opened_folder
        if kind not in EXPORT_KINDS:
            self.refused.emit("export", "invalid", kind)
            return
        if folder is None:
            self.refused.emit("export", "not-found", "")
            return
        if _is_active(folder, self._active()):
            self.refused.emit("export", "in-run", str(folder))
            return
        self._launch(
            f"export:{folder}",
            lambda: _write_export(folder, kind),
            self._exported,
            self._told("export"),
            busy=[folder],
        )

    def _exported(self, paths: list[str]) -> None:
        folder = self._opened_folder
        if folder is not None and paths and Path(paths[0]).parent.parent == folder:
            self.opened = {**self.opened, "exports": _exports_of(folder)}
        # One file: its path; several (a plot each): the folder they are in.
        shown = (
            paths[0] if len(paths) == 1 else str(Path(paths[0]).parent) if paths else ""
        )
        self.done.emit("export", shown)

    @action("exportList", str)
    def exportList(self, kind: str) -> None:
        """Write the runs now listed (after the filter) as ``csv`` or ``feather`` into the project folder."""
        project = self._project_folder
        if kind not in LIST_KINDS:
            self.refused.emit("exportList", "invalid", kind)
            return
        if project is None:
            self.refused.emit("exportList", "not-found", "")
            return
        rows = [
            self._summaries[index].row(relative_to=self._list_base(project))
            for index in self._shown
        ]
        path = project / f"runs.{kind}"
        listed = [self._summaries[index].folder for index in self._shown]
        self._launch(
            "exportList",
            lambda: _write_list(rows, path, kind),
            lambda written: self.done.emit("exportList", written),
            self._told("exportList"),
            busy=listed,
        )

    # The file manager, the trash and the form.

    @action("show", str)
    def show(self, folder: str) -> None:
        """Show a run's folder in the file manager (``""``: the opened run's)."""
        path = self._opened_folder if not folder else self._run_folder(folder)
        if path is None:
            self.refused.emit("show", "not-found", folder)
            return
        shown = show_folder(path, self._context.data_folder.path)
        if shown is None:
            self.refused.emit("show", "not-found", folder)
        elif not shown:
            self.refused.emit("show", "os-error", str(path))
        else:
            self.done.emit("show", str(path))

    @action("trash", str)
    def trash(self, folder: str) -> None:
        """Move a run's folder to the system's trash, in a job (`done`/`refused` later); not the
        run that is going (`in-run`)."""
        path = self._run_folder(folder)
        if path is None:
            self.refused.emit("trash", "not-found", folder)
            return
        if _is_active(path, self._active()):
            self.refused.emit("trash", "in-run", folder)
            return
        if self._refuse_busy("trash", [path]):
            return
        self._launch(
            f"trash:{path}",
            lambda: (path, folder, *_move_to_trash(path)),
            self._trashed,
            self._told("trash"),
        )

    def _trashed(self, outcome: tuple[Path, str, bool, str]) -> None:
        path, folder, moved, why = outcome
        if not moved:
            self.refused.emit("trash", "no-trash", why)
            return
        if self._opened_folder == path:
            self._clear_opened()
        self.reload()
        self.done.emit("trash", folder)

    @action("useParameters", str)
    def useParameters(self, folder: str) -> None:
        """Ask the form for the run's experiment to start from its parameters and sample; for a
        run of another project the open project must offer its experiment (else `not-here`)."""
        path = self._run_place(folder)
        if path is None:
            self.refused.emit("useParameters", "not-found", folder)
            return
        user = self._shell.current_user()
        within = user.folder if user is not None else None
        trash = core_analyses.system_trash()
        self._launch(
            "useParameters",
            lambda: _read_to_use(path, folder, within, trash),
            self._values_read,
            self._told("useParameters", _code_of),
        )

    def _values_read(self, outcome: tuple[Path, str, Any, list[Path] | None]) -> None:
        path, folder, record, inputs = outcome
        if record is None:  # not a run any more
            self.refused.emit("useParameters", "not-found", folder)
            return
        if inputs is not None:  # an analysis result: its form, on the runs it read
            self._analysis_wanted(record, inputs)
            return
        ref = _entry_ref(record)
        if ref is None:
            self.refused.emit("useParameters", "unreadable", folder)
            return
        if path.parent != self._project_folder and not self._offered(ref):
            self.refused.emit("useParameters", "not-here", ref)
            return
        values = {
            str(item["name"]): item.get("value")
            for item in record.get("parameters") or ()
            if isinstance(item, Mapping) and "name" in item
        }
        sample = str(record.get("sample") or "")
        self.parametersWanted.emit(ref, values, sample, _picks_of(record))

    def _analysis_wanted(self, record: Mapping[str, Any], inputs: list[Path]) -> None:
        """`useParameters` of an analysis result: its analysis, the runs it read (each found
        now) and its parameters; `no-inputs` when one of them is gone or none was recorded."""
        made = read_record(record).made_by
        if not inputs or not (made.get("plugin") and made.get("entry")):
            self.refused.emit("useParameters", "no-inputs", "")
            return
        values = {
            str(item["name"]): item.get("value")
            for item in record.get("parameters") or ()
            if isinstance(item, Mapping) and "name" in item
        }
        self.analysisWanted.emit(
            f"{made['plugin']}:{made['entry']}", [str(path) for path in inputs], values
        )

    @Slot(str, result=bool)
    def useBlocked(self, folder: str) -> bool:
        """Whether `useParameters` would say `not-here` for the run in `folder`: a run of
        another project whose experiment this project does not offer. Answered from what
        the list read, not from the disk."""
        ref = self._refs.get(folder)
        if ref is None or Path(folder).parent == self._project_folder:
            return False
        return not self._offered(ref)

    def _offered(self, ref: str) -> bool:
        """Whether the experiments on offer now include `ref`."""
        offers = self._experiments.offers if self._experiments is not None else []
        return any(offer.get("ref") == ref for offer in offers)

    # The end.

    # Tidying: a run's details, moving runs, trashing many.

    def _refuse(self, action: str, error: tidy.Refused) -> None:
        self.refused.emit(action, _CODES.get(error.code, error.code), one_line(error))

    def _follow_rows(self, moves: Mapping[Path, Path], **fields: str) -> None:
        """Runs went to new folders (and `fields` of them changed): rows, selection and
        opened run follow, in place. An open job in flight is dropped and the run it
        was opening is opened again, at its new folder if it moved."""
        pending = self._opening
        self.drop_launches("open")
        active, language = self._active(), self._context.language
        declared, choices = self._declared(), self._choices()
        for index, summary in enumerate(self._summaries):
            new = moves.get(summary.folder)
            if new is not None:
                changed = replace(summary, folder=new, **fields)
                if str(summary.folder) in self._refs:
                    self._refs[str(new)] = self._refs.pop(str(summary.folder))
                self._summaries[index] = changed
                self._all[index] = _row(changed, active, language, declared, choices)
                self._haystacks[index] = _haystack(changed, language, declared, choices)
        texts = {str(old): str(new) for old, new in moves.items()}
        self.selection = [texts.get(one, one) for one in self.selection]
        if self._anchor in texts:
            self._anchor = texts[self._anchor]
        opened = self._opened_folder
        if opened is not None and opened in moves:
            new = moves[opened]
            self._opened_folder = new
            if "name" in fields:
                self._opened_name = fields["name"]
                self._opened_name_parts = fields.get(
                    "name_parts", self._opened_name_parts
                )
            self.opened = {
                **self.opened,
                "folder": str(new),
                "folderName": new.name,
                "exports": _exports_of(new),
                **self._place(new),
                **{k: v for k, v in fields.items() if k not in ("name_parts",)},
                "name": self._shown_name(),
            }
        self._apply_filter(force=True)
        if pending is not None:
            self._start_open(moves.get(pending, pending))

    def _follow(self, moves: Mapping[Path, Path], **fields: str) -> None:
        """`_follow_rows`, then the list is read again: a list job already in flight
        must not bring back what it read before the change."""
        self._follow_rows(moves, **fields)
        self.reload()

    def _drop_rows(self, folders: Collection[Path]) -> None:
        """Take runs in `folders` out of the list (they are not in this project now)."""
        gone = set(folders)
        keep = [
            index
            for index, summary in enumerate(self._summaries)
            if summary.folder not in gone
        ]
        if len(keep) == len(self._summaries):
            return
        self._summaries = [self._summaries[index] for index in keep]
        self._all = [self._all[index] for index in keep]
        self._haystacks = [self._haystacks[index] for index in keep]
        self._apply_filter(force=True)
        self.total = len(self._all)

    def _drop(self, folders: Collection[Path]) -> None:
        """`_drop_rows`, then the list is read again (as `_follow`)."""
        self._drop_rows(folders)
        self.reload()

    @action("edit", str, str, str, str)
    def editDetails(self, folder: str, name: str, sample: str, notes: str) -> None:
        """Change a run's name, sample and notes (the core's `edit_run`); a new name renames
        its folder. ``done("edit", new folder)``; a run going is `in-run`, one being
        written (an export, its notes) `busy`."""
        path = self._run_folder(folder)
        if path is None:
            self.refused.emit("edit", "not-found", folder)
            return
        if self._refuse_busy("edit", [path]):
            return
        # the name the app showed for an analysis result is not a new name: the record keeps its own
        shown = next((s for s in self._summaries if s.folder == path), None)
        fields: dict[str, Any] = {"name": name.strip()}
        if (
            shown is not None
            and shown.name_parts
            and name.strip()
            == analysis_name(shown.name, shown.name_parts, self._context.language)
        ):
            name = fields["name"] = shown.name
        elif shown is not None and name.strip() != shown.name:
            fields["name_parts"] = {}  # a name typed: the core drops the parts
        try:
            new = tidy.edit_run(
                path, name=name, sample=sample, notes=notes, active=self._active()
            )
        except tidy.Refused as error:
            self._refuse("edit", error)
            return
        # a run left running is completed by the core: the list is read again anyway
        self._follow({path: new}, sample=sample.strip(), notes=notes, **fields)
        self.done.emit("edit", str(new))

    @action("move", "QVariantList", str)
    def move(self, folders: list, project: str) -> None:
        """Move runs into `project` (a project folder name of the user); ``done("move",
        "<count>\t<project>")``."""
        user = self._shell.current_user()
        if user is None:
            self.refused.emit("move", "not-found", project)
            return
        if project not in self._context.data_folder.projects(user):
            self.refused.emit("move", "not-a-project", project)
            return
        paths = self._movable(folders)
        if paths is None:
            return
        self._move(paths, user.folder / project)

    @action("move", "QVariantList", str)
    def moveToNew(self, folders: list, name: str) -> None:
        """Make project `name` and move runs into it."""
        user = self._shell.current_user()
        if user is None:
            self.refused.emit("move", "not-found", name)
            return
        name = name.strip()
        if not name:
            self.refused.emit("move", "empty-name", "")
            return
        if "/" in name or "\\" in name:
            self.refused.emit("move", "separator", name)
            return
        data_folder = self._context.data_folder
        wanted = folder_name(name).casefold()
        if any(one.casefold() == wanted for one in data_folder.projects(user)):
            self.refused.emit("move", "exists", name)
            return
        paths = self._movable(folders)
        if paths is None:
            return  # refused before the project is made, so none is left empty
        try:
            target = data_folder.project_folder(user, name)
        except ValueError as error:
            self.refused.emit("move", "invalid", one_line(error))
            return
        self._move(paths, target)  # a system failure now leaves the new project

    def _movable(self, folders: list) -> list[Path] | None:
        """The runs named in `folders`, or None after a refusal: not found, none, one
        going or one being written."""
        paths: list[Path] = []
        for text in dict.fromkeys(str(one) for one in folders):
            path = self._run_folder(text)
            if path is None:
                self.refused.emit("move", "not-found", text)
                return None
            paths.append(path)
        if not paths:
            self.refused.emit("move", "invalid", "no run")
            return None
        active = self._active()
        for path in paths:
            if _is_active(path, active) or isinstance(active, AnyFolder):
                self.refused.emit("move", "in-run", str(path))
                return None
        if self._refuse_busy("move", paths):
            return None
        return paths

    def _move(self, paths: list[Path], target: Path) -> bool:
        """Move the checked runs `paths` into the project folder `target`; whether moved."""
        try:
            new = tidy.move_runs(paths, target, active=self._active())
        except tidy.Refused as error:
            self._refuse("move", error)
            if error.code == "os":  # some moved: read again
                opened = self._opened_folder
                if opened is not None and not opened.exists():
                    self._clear_opened()
                self.reload()
            return False
        self._follow_rows(dict(zip(paths, new)))
        if self._scope == "project":
            self._drop_rows(new)
        self.reload()
        self.done.emit("move", f"{len(new)}\t{target.name}")
        return True

    @action("trash", "QVariantList")
    def trashMany(self, folders: list) -> None:
        """Move the folders of runs to the system's trash, in a job (``done("trash",
        "<count>")`` later); none when one run is going (`in-run`) or being written
        (`busy`). A failure after some went says ``"<count>\\t<reason>"``."""
        paths: list[Path] = []
        for text in dict.fromkeys(str(one) for one in folders):
            path = self._run_folder(text)
            if path is None:
                self.refused.emit("trash", "not-found", text)
                return
            paths.append(path)
        if not paths:
            self.refused.emit("trash", "not-found", "")
            return
        active = self._active()
        for path in paths:
            if _is_active(path, active):
                self.refused.emit("trash", "in-run", str(path))
                return
        if self._refuse_busy("trash", paths):
            return
        # No drop with the project: the runs are trashed all the same, and the window must
        # hear of it once (what the rows and the opened run say is checked, not assumed).
        self._launch(
            "trashMany",
            lambda: _trash_all(paths),
            self._many_trashed,
            self._many_failed,
        )

    def _many_failed(self, error: BaseException) -> None:
        self._told("trash")(error)
        self.reload()  # some may have gone

    def _many_trashed(self, tried: list[tuple[Path, bool, str]]) -> None:
        gone = [path for path, moved, _ in tried if moved]
        if self._opened_folder in gone:
            self._clear_opened()
        if gone:
            self.reload()
        failed = [why for _, moved, why in tried if not moved]
        if failed:
            detail = f"{len(gone)}\t{failed[0]}" if gone else failed[0]
            self.refused.emit("trash", "no-trash", detail)
            return
        self.done.emit("trash", str(len(gone)))

    def project_renamed(self, old: str, new: str) -> None:
        """A project of the user was renamed (folder names): rows, and the
        opened run under the old folder follow it; the list is read again."""
        user = self._shell.current_user()
        if user is not None and old != new:
            paths = [summary.folder for summary in self._summaries]
            if self._opened_folder is not None:
                paths.append(self._opened_folder)
            moves = {
                path: user.folder / new / path.name
                for path in paths
                if path.parent == user.folder / old
            }
            if moves:
                self._follow_rows(moves)
            self.reload()

    def shutdown(self) -> None:
        """Wait for the jobs (the app is quitting); one that does not end is left, its result unread."""
        self._shut = True
        for key in self.join_launches(JOIN_WAIT):
            log.error("A runs job (%s) did not end in %s seconds", key, JOIN_WAIT)
        self.drop_launches()

    def release(self) -> None:
        """Cut what this bridge keeps to itself, after `shutdown()`: what is in flight and the data.

        The bridge then dies with the last name of it, by reference counting, on the thread that calls
        this (see `Running.close`)."""
        self._shut = True
        self.release_launches()
        self._plots = []
        self._summaries, self._all, self._haystacks, self.rows = [], [], [], []
        self.selection, self._anchor = [], None
