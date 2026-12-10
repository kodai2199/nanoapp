"""Analyses and the runs they read (M8): which analyses fit some runs, the inputs they
are given, the run of one, and the links between a run and the analyses of it.

An analysis is an entry of a plugin that reads finished runs. Which ones fit a selection is
decided from manifests and the runs' records alone (``offers``): no worker is started. The
inputs (``prepare``) are read from each run's Parquet table in SI units, and ``run_analysis``
hands them to a ``Runner``, which runs the analysis as it runs an experiment, with no bench.
The result is a record like a run's whose ``source`` is the runs it read (``record.Inputs``).

Standard library, ``pyarrow``, the core's own modules (never a plugin's code).
"""

from __future__ import annotations

import functools
import json
import os
import sys
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from nanoapp_sdk.tooling.manifest import AnalysisSpec

from nanoapp_core import names, samples, table
from nanoapp_core.datafolder import RunSummary, _subfolders, _summary, is_run
from nanoapp_core.errors import Refused
from nanoapp_core.plugins import Coded, Plugin, PluginNotFound, resolve, suggested_refs
from nanoapp_core.record import RUN_FILE, Input, Inputs, RecordFormatError, read_record
from nanoapp_core.jsonio import read_json
from nanoapp_core.runner import Runner, SaveTo
from nanoapp_core.table import StoredRun

__all__ = [
    "InputColumn",
    "Offer",
    "Resolved",
    "Unfit",
    "analyses_of",
    "offer_for",
    "offers",
    "prepare",
    "resolve_inputs",
    "run_analysis",
    "sample_fields",
    "same_unit",
    "scale",
    "system_trash",
]

_SUGGESTED = (
    3  # analyses at the top: the experiment's, then the last used, up to this many
)

# SI prefixes by power of ten; "u" and the Greek mu both stand for micro.
_PREFIXES = {
    "T": 12,
    "G": 9,
    "M": 6,
    "k": 3,
    "m": -3,
    "µ": -6,
    "μ": -6,
    "u": -6,
    "n": -9,
    "p": -12,
    "f": -15,
}
_OHM = {"ohm", "Ohm", "\u03a9", "\u2126"}  # ohm: Greek capital omega, ohm sign
_BASES = frozenset(
    {"A", "V", "W", "S", "s", "m", "F", "H", "Hz", "K", "C", "T", "J", "N", "Pa"} | _OHM
)


@functools.cache
def _split(unit: str) -> tuple[int, str]:
    """`(power of ten, base unit)` of a unit text: ``mA`` is ``(-3, "A")``. A unit that is
    no prefix and base unit (``mV/dec``, ``cm2/Vs``, ``""``) is its own base, power 0."""
    unit = unit.strip()
    power = 0
    base = unit
    if unit not in _BASES and len(unit) > 1 and unit[0] in _PREFIXES:
        if unit[1:] in _BASES:
            power, base = _PREFIXES[unit[0]], unit[1:]
    return power, "ohm" if base in _OHM else base


def same_unit(a: str, b: str) -> bool:
    """Whether two unit texts measure the same thing, prefixes resolved: ``mA`` is ``A``."""
    return _split(a)[1] == _split(b)[1]


def scale(unit: str, wanted: str) -> int:
    """The power of ten that turns a number in `unit` into one in `wanted` (the same base)."""
    return _split(unit)[0] - _split(wanted)[0]


@dataclass(frozen=True)
class InputColumn:
    """One column an analysis reads: the run columns that can stand for it and the pre-pick."""

    name: str
    unit: str
    optional: bool
    candidates: tuple[str, ...]  # columns of the same unit in every run
    pick: str | None  # the pre-picked one; None when optional and nothing fits well


@dataclass(frozen=True)
class Offer:
    """An analysis that fits the runs, and how its input columns would be read."""

    ref: str  # "plugin:module:object"
    name: str | Mapping[str, str]  # as declared: text, or one text per language
    plugin: str
    decl: AnalysisSpec
    columns: tuple[InputColumn, ...]
    suggested: bool = False  # the runs' experiment names it
    last_used: bool = False  # it was the choice for this experiment before

    @property
    def mapping(self) -> dict[str, str]:
        """The pre-picked run column of each input column that has one."""
        return {c.name: c.pick for c in self.columns if c.pick is not None}


@dataclass(frozen=True)
class _Fit:
    """What the runs in hand offer: one per call, shared by every analysis tested."""

    count: int
    by_base: Mapping[str, tuple[str, ...]]  # base unit -> columns every run has in it
    experiment: str | None  # "plugin:entry" when every run is of one
    suggested: tuple[str, ...]  # the refs of the analyses that experiment suggests
    used: Mapping[str, Mapping[str, str]]  # analysis ref -> columns, newest first


# --- what a run is --------------------------------------------------------------------


def _error(text: str, code: str, **facts: object) -> ValueError:
    """A ValueError whose message is a `Coded` sentence: `_refusal` keeps its code and facts."""
    return ValueError(Coded(text, code, **facts))


def _refusal(error: BaseException) -> Refused:
    """The `Refused` a lower error becomes: its sentence, and a `code` and `detail` (the
    facts) the app words: a coded error keeps its own, an `OSError` is ``os-error``
    (`reason`), a record in another format ``record-format`` (`found`), anything else
    ``unreadable`` (`reason`: what the reader said)."""
    first = error.args[0] if error.args else ""
    if isinstance(first, Coded):
        return Refused(str(first), first.code, dict(first.facts))
    if isinstance(error, OSError):
        return Refused(str(error), "os-error", {"reason": error.strerror or str(error)})
    if isinstance(error, RecordFormatError):
        return Refused(str(error), "record-format", {"found": error.found})
    return Refused(str(error), "unreadable", {"reason": str(error)})


def _record(run: object) -> Mapping:
    """The record of a run given as a record, a ``RunSummary``, a ``StoredRun`` or a folder."""
    if isinstance(run, Mapping):
        return run
    if isinstance(run, StoredRun):
        return run.record
    folder = _folder(run)
    try:
        return read_record(folder).raw
    except FileNotFoundError:
        raise _error(
            f"{folder} is not a run: it has no {RUN_FILE}.",
            "not-a-run",
            folder=str(folder),
        ) from None


def _folder(run: object) -> Path:
    if isinstance(run, (StoredRun, RunSummary)):
        return Path(run.folder)
    if isinstance(run, (str, os.PathLike)):
        return Path(run)
    raise TypeError(f"{run!r} is not a run folder")


def _experiment(records: Sequence[Mapping]) -> tuple[str, str] | None:
    found = set()
    for record in records:
        made = record.get("made_by")
        if (
            not isinstance(made, Mapping)
            or made.get("kind", "experiment") != "experiment"
        ):
            return None
        found.add((str(made.get("plugin") or ""), str(made.get("entry") or "")))
    if len(found) != 1:
        return None
    pair = found.pop()
    return pair if all(pair) else None


def _columns(record: Mapping) -> dict[str, str]:
    return {
        str(c["name"]): c.get("unit") or ""
        for c in record.get("columns") or ()
        if isinstance(c, Mapping) and "name" in c
    }


def _going(record: Mapping, folder: object = None) -> Coded:
    """The sentence that refuses a run still being recorded: it is read once it has ended."""
    label = record.get("name") or record.get("run") or folder or "a run"
    return Coded(
        f"Run '{label}' is still being recorded; analyse it once it has finished.",
        "still-recording",
        run=str(label),
    )


def _fit(
    plugins: Sequence[Plugin],
    records: Sequence[Mapping],
    user_folder: Path | str | None,
) -> _Fit:
    for record in records:
        if record.get("state") == "running":
            raise _refusal(ValueError(_going(record)))
    common: dict[str, str] | None = None
    for record in records:
        units = {name: _split(unit)[1] for name, unit in _columns(record).items()}
        common = (
            units
            if common is None
            else {n: b for n, b in common.items() if units.get(n) == b}
        )
    by_base: dict[str, list[str]] = {}
    for name, base in (common or {}).items():
        by_base.setdefault(base, []).append(name)
    experiment = _experiment(records)
    key = f"{experiment[0]}:{experiment[1]}" if experiment else None
    suggested: tuple[str, ...] = ()
    if experiment:
        for plugin in plugins:
            for entry in plugin.entries:
                if (
                    plugin.name,
                    entry.ref,
                ) == experiment and entry.kind == "experiment":
                    suggested = suggested_refs(plugins, plugin, entry)
    used = samples.mappings(user_folder, key) if user_folder and key else {}
    return _Fit(
        len(records),
        {base: tuple(found) for base, found in by_base.items()},
        key,
        suggested,
        used,
    )


def _pick(wanted: str, candidates: tuple[str, ...], last: str | None) -> str | None:
    """The candidate that is called `wanted`: the same name, the same without regard to
    case, the same without ``_``; then the one last chosen. None when none is."""

    def plain(text: str) -> str:
        return text.casefold().replace("_", "")

    for same in (
        lambda c: c == wanted,
        lambda c: c.casefold() == wanted.casefold(),
        lambda c: plain(c) == plain(wanted),
    ):
        for candidate in candidates:
            if same(candidate):
                return candidate
    return last if last in candidates else None


def _match(decl: AnalysisSpec, fit: _Fit, ref: str) -> tuple[InputColumn, ...] | Coded:
    """The input columns of `decl` for these runs, or why it does not fit (a sentence)."""
    runs = decl.runs
    if fit.count < runs.min:
        return Coded(
            f"needs at least {runs.min} run{'' if runs.min == 1 else 's'}",
            "few-runs",
            count=runs.min,
        )
    if runs.max is not None and fit.count > runs.max:
        return Coded(
            f"takes at most {runs.max} run{'' if runs.max == 1 else 's'}",
            "many-runs",
            count=runs.max,
        )
    last = fit.used.get(ref, {})
    found = []
    for name, unit in runs.columns.items():
        candidates = fit.by_base.get(_split(unit)[1], ())
        optional = name in runs.optional
        if not candidates and not optional:
            where = f"in {unit}" if unit else "without a unit"
            return Coded(
                f"needs a column '{name}' {where} in every run",
                "column",
                column=name,
                unit=unit,
            )
        pick = _pick(name, candidates, last.get(name))
        if pick is None and candidates and not optional:
            pick = candidates[0]
        found.append(InputColumn(name, unit, optional, candidates, pick))
    return tuple(found)


def _offer(plugin: Plugin, decl: AnalysisSpec, fit: _Fit) -> Offer | Coded:
    ref = f"{plugin.name}:{decl.entry}"
    columns = _match(decl, fit, ref)
    if isinstance(columns, Coded):
        return columns
    return Offer(ref, decl.name, plugin.name, decl, columns)


def offers(
    plugins: Sequence[Plugin],
    runs: Sequence[object],
    *,
    user_folder: Path | str | None = None,
) -> list[Offer]:
    """Every installed analysis that fits `runs`, in the order to show them.

    `runs` are run records, ``RunSummary``, ``StoredRun`` or run folders. An analysis fits
    when the number of runs is within its bounds and each input column it needs has a column
    of the same unit (prefixes resolved: ``mA`` fits ``A``) in every run; an optional one
    may have none. Decided from manifests and records alone, no worker.

    Order: the analyses the runs' experiment names (its own order), then the last ones used
    on it (from `user_folder`'s ``samples.json``) up to three in all, then the rest by name.
    Each offer holds, per input column, the candidates and the pre-pick: the column of the
    same name (then without regard to case, then without ``_``), else the last choice for the
    experiment, else (a needed column only) the first of that unit.
    """
    records = [_record(run) for run in runs]
    if not records:
        return []
    fit = _fit(plugins, records, user_folder)
    found: list[Offer] = []
    for plugin in plugins:
        if plugin.problem is not None:
            continue
        for decl in plugin.analyses:
            offer = _offer(plugin, decl, fit)
            if not isinstance(offer, str):
                found.append(offer)
    return _ordered(found, fit)


@dataclass(frozen=True)
class Unfit:
    """An installed analysis that does not fit the runs, and what they lack."""

    ref: str
    name: str | Mapping[str, str]
    plugin: str
    code: str  # "few-runs", "many-runs" or "column"
    detail: tuple  # (the count,) or (the input column, its unit)


def _lack(decl: AnalysisSpec, fit: _Fit) -> tuple[str, tuple] | None:
    """Why `decl` does not fit (the code and detail of `Unfit`), None when it does."""
    runs = decl.runs
    if fit.count < runs.min:
        return "few-runs", (runs.min,)
    if runs.max is not None and fit.count > runs.max:
        return "many-runs", (runs.max,)
    for name, unit in runs.columns.items():
        if name not in runs.optional and not fit.by_base.get(_split(unit)[1]):
            return "column", (name, unit)
    return None


def unfit(
    plugins: Sequence[Plugin],
    runs: Sequence[object],
    *,
    user_folder: Path | str | None = None,
) -> list[Unfit]:
    """Every installed analysis `offers` leaves out for `runs`, by name, and why: too few or
    too many runs, or the first input column the runs lack. Manifests and records alone."""
    records = [_record(run) for run in runs]
    if not records:
        return []
    fit = _fit(plugins, records, user_folder)
    found: list[Unfit] = []
    for plugin in plugins:
        if plugin.problem is not None:
            continue
        for decl in plugin.analyses:
            lack = _lack(decl, fit)
            if lack is not None:
                found.append(
                    Unfit(f"{plugin.name}:{decl.entry}", decl.name, plugin.name, *lack)
                )
    found.sort(key=lambda u: (names.plain_text(u.name).casefold(), u.ref))
    return found


def _ordered(found: list[Offer], fit: _Fit) -> list[Offer]:
    recent = list(fit.used)
    top = [
        (fit.suggested.index(offer.ref), offer)
        for offer in found
        if offer.ref in fit.suggested
    ]
    suggested_refs = {offer.ref for _, offer in top}
    top.sort(key=lambda item: item[0])
    ordered = [replace(offer, suggested=True) for _, offer in top]
    used = sorted(
        (o for o in found if o.ref in recent and o.ref not in suggested_refs),
        key=lambda o: recent.index(o.ref),
    )
    room = max(_SUGGESTED - len(ordered), 0)
    ordered += [replace(o, last_used=True) for o in used[:room]]
    taken = {o.ref for o in ordered}
    rest = [o for o in found if o.ref not in taken]
    rest.sort(key=lambda o: (names.plain_text(o.name).casefold(), o.ref))
    return ordered + rest


def offer_for(
    plugins: Sequence[Plugin],
    ref: str,
    runs: Sequence[object],
    *,
    user_folder: Path | str | None = None,
) -> Offer:
    """The `Offer` of the one analysis `ref` names for `runs`; `Refused` says why not.

    `ref` is a plugin name (when it has one analysis) or ``plugin:module:object``.
    """
    try:
        entry = resolve(plugins, ref, "analysis")
    except PluginNotFound as exc:
        raise Refused(str(exc), exc.code, dict(exc.facts)) from None
    plugin = next(p for p in plugins if p.name == entry.plugin)
    decl = entry.spec
    if not runs:
        raise Refused("No runs were given to analyse.", "no-runs", {})
    found = _offer(plugin, decl, _fit(plugins, [_record(r) for r in runs], user_folder))
    if isinstance(found, Coded):
        raise Refused(
            f"{names.plain_text(decl.name)} {found}.",
            found.code,
            {
                **found.facts,
                "ref": f"{plugin.name}:{decl.entry}",
                "name": decl.name or decl.entry,
            },
        )
    return found


# --- inputs ---------------------------------------------------------------------------


def _chosen(offer: Offer, mapping: Mapping[str, str] | None) -> dict[str, str]:
    """The run column of each input column: the pre-picks, over them what `mapping` says."""
    known = {c.name: c for c in offer.columns}
    for name in mapping or {}:
        if name not in known:
            raise _error(
                f"The analysis has no input column '{name}'; "
                f"its columns are: {', '.join(known)}.",
                "no-input-column",
                column=name,
                columns=list(known),
            )
    chosen = {**offer.mapping, **dict(mapping or {})}
    for column in offer.columns:
        if column.name not in chosen and not column.optional:
            raise _error(
                f"No column was chosen for '{column.name}'.",
                "no-column-chosen",
                column=column.name,
            )
    return chosen


def _numbers(
    data, column: str, unit: str, wanted: str, label: str
) -> list[float | None]:
    """The values of `column` as floats in the unit `wanted` (they are in `unit`)."""
    if not same_unit(unit, wanted):
        raise _error(
            f"Run '{label}': column '{column}' is in {unit or 'no unit'}, "
            f"but the analysis needs {wanted or 'no unit'}.",
            "unit-differs",
            run=label,
            column=column,
            unit=unit,
            wanted=wanted,
        )
    try:
        return table.numbers(data, column, scale(unit, wanted))
    except ValueError as error:
        first = error.args[0] if error.args else ""
        if isinstance(first, Coded):
            raise _error(
                f"Run '{label}': {first}.", first.code, run=label, **first.facts
            ) from None
        raise _error(
            f"Run '{label}': {error}.", "unreadable", reason=str(error)
        ) from None


def sample_fields(decl: AnalysisSpec) -> list[str]:
    """The names of the analysis's ``remember="sample"`` parameters, in declared order."""
    return [str(p["name"]) for p in decl.parameters if p.get("remember") == "sample"]


def _read(
    offer: Offer,
    runs: Sequence[object],
    chosen: Mapping[str, str],
    values: Mapping[str, Mapping[str, object]] | None = None,
) -> list[tuple[dict, dict[str, str]]]:
    """`(the input of one run as `start` carries it, the columns it used)` for each run.

    `values` is `{sample: {field: value}}`: each run's input carries its own sample's.
    """
    found = []
    fields = sample_fields(offer.decl)
    for run in runs:
        folder = _folder(run)
        try:  # a run being recorded is neither read nor sealed: open_run would do both
            head = read_json(folder / RUN_FILE)
        except FileNotFoundError:
            raise _error(
                f"{folder} is not a run: it has no {RUN_FILE}.",
                "not-a-run",
                folder=str(folder),
            ) from None
        if head.get("state") == "running":
            raise ValueError(_going(head, folder.name))
        stored = table.open_run(folder)
        record = stored.record
        label = str(record.get("name") or folder.name)
        data = stored.table()
        units = stored.units
        columns: dict[str, list] = {}
        used: dict[str, str] = {}
        have: dict[str, str] = {}
        for column in offer.columns:
            source = chosen.get(column.name)
            if source is None:
                continue
            if source not in data.column_names:
                if column.optional:
                    continue
                raise _error(
                    f"Run '{label}' has no column '{source}'.",
                    "no-run-column",
                    run=label,
                    column=source,
                )
            columns[column.name] = _numbers(
                data, source, units.get(source, ""), column.unit, label
            )
            used[column.name] = source
            have[column.name] = column.unit
        parameters = {
            str(p["name"]): p.get("value")
            for p in record.get("parameters") or ()
            if isinstance(p, Mapping) and "name" in p
        }
        sample = str(record.get("sample") or "")
        mine = (values or {}).get(sample) or {}
        item = {
            "id": str(record.get("run") or ""),
            "name": label,
            "sample": sample,
            "fields": {name: mine[name] for name in fields if name in mine},
            "parameters": parameters,
            "units": have,
            "columns": columns,
        }
        found.append((item, used))
    return found


def prepare(
    offer: Offer,
    runs: Sequence[object],
    mapping: Mapping[str, str] | None = None,
    values: Mapping[str, Mapping[str, object]] | None = None,
) -> list[dict]:
    """The ``inputs`` of the ``start`` an analysis gets (protocol 4), one item per run.

    Each item is ``{"id", "name", "sample", "fields": {name: value}, "parameters": {name:
    value}, "units", "columns": {input column: [floats]}}``. ``fields`` holds the values of
    the analysis's sample fields that `values` (``{sample: {field: value}}``) has for the
    run's own sample. The columns read from the run's Parquet table in the unit
    the analysis declares for them (``mA`` becomes ``A``). `mapping` overrides the pre-picks:
    ``{input column: run column}``. A column missing from a run is left out when the analysis
    says it is optional. ValueError, a sentence, when a needed column is not chosen or a
    chosen one is missing, is text, or is of another unit.
    """
    return [item for item, _ in _read(offer, runs, _chosen(offer, mapping), values)]


# --- running --------------------------------------------------------------------------


def _home(first: Path, record: Mapping) -> tuple[Path, Path | None]:
    """`(project folder, user folder)` of a run: where its record says it was made, found
    among the folders it is in; the folder it is in and None when that is not found."""
    user = record.get("user")
    owner = user.get("folder") if isinstance(user, Mapping) else None
    if isinstance(owner, str) and owner:
        for parent in first.parents:
            if parent.parent.name == owner and parent != first:
                return parent, parent.parent
    return first.parent, None


def _relative(path: Path, start: Path) -> str:
    try:
        return Path(os.path.relpath(path, start)).as_posix()
    except ValueError:  # another drive
        return path.as_posix()


def _title(decl: AnalysisSpec, label: str, count: int) -> tuple[str, dict[str, object]]:
    """The name of an analysis's result in English (``Threshold voltage · 4 runs``, or the run's)
    and its parts, the record's ``name_parts``: the analysis' entry, its name as declared (a
    text, or one per language), the run count and, for one run, that run's name. The app words
    the parts in its language; the English text is for the command line and older readers."""
    what = names.plain_text(decl.name) or decl.entry
    parts: dict[str, object] = {
        "analysis": decl.entry,
        "name": decl.name or decl.entry,
        "runs": count,
    }
    if count == 1:
        parts["label"] = label
    return f"{what} · {label if count == 1 else f'{count} runs'}", parts


def run_analysis(
    runner: Runner,
    ref: str,
    runs: Sequence[object],
    params: Mapping[str, object] | None = None,
    mapping: Mapping[str, str] | None = None,
    *,
    name: str | None = None,
    user_folder: Path | str | None = None,
    sample_values: Mapping[str, Mapping[str, object]] | None = None,
) -> str:
    """Start the analysis `ref` on `runs` through `runner` (no bench); returns the run id.

    `runs` are folders (or ``RunSummary`` / ``StoredRun``) of finished runs. `params` are
    the analysis's form parameters; `mapping` the run column for each input column (default:
    the pre-picks). A ``Param(remember="sample")`` field has one value per sample:
    `sample_values` is ``{sample: {field: value}}`` (a sample missing there takes the
    field from `params`, else what the sample remembers), and each run's input carries its
    own sample's values. Like ``Runner.start`` it returns once the worker is going and the
    runner's events and ``wait()`` tell the rest; Stop is ``runner.stop()``.

    The result is saved in the project of the first run, named `name` or
    ``<analysis> · <n> runs`` (``<analysis> · <run's name>`` for one run), with the sample
    when the runs share one. `user_folder`, when given, is where ``samples.json`` is read
    and written: the sample fields of each sample and the columns chosen are remembered
    once it has started. `Refused` (a sentence) when the analysis does not fit the runs or
    is refused.
    """
    try:
        folders = [_folder(run) for run in runs]
        records = [_record(run) for run in runs]
    except (OSError, ValueError, TypeError) as error:
        raise _refusal(error) from None
    offer = offer_for(runner.plugins, ref, runs, user_folder=user_folder)
    decl = offer.decl
    project, _ = _home(folders[0], records[0])
    owner = Path(user_folder) if user_folder else None
    present = list(dict.fromkeys(str(r.get("sample") or "") for r in records))
    sample = present[0] if len(present) == 1 else ""
    values = dict(params or {})
    fields = sample_fields(decl)
    each: dict[str, dict[str, object]] = {}
    for one in present:
        mine = dict((sample_values or {}).get(one) or {})
        kept = samples.remembered(owner, one) if owner is not None and one else {}
        for field_name in fields:
            if field_name in mine:
                continue
            if field_name in values:
                mine[field_name] = values[field_name]
            elif field_name in kept:
                mine[field_name] = kept[field_name]
        each[one] = mine
    by_sample: dict[str, dict[str, object]] = {}
    for field_name in fields:  # the record shows the value the samples agree on
        values.pop(field_name, None)
        agreed = [mine[field_name] for mine in each.values() if field_name in mine]
        if (
            len(agreed) == len(each)
            and agreed[0] is not None
            and all(v == agreed[0] for v in agreed)
        ):
            values[field_name] = agreed[0]
        else:  # or, when they differ, what each had
            had = {
                one: mine[field_name]
                for one, mine in each.items()
                if one and mine.get(field_name) is not None
            }
            if had:
                by_sample[field_name] = had
    try:
        chosen = _chosen(offer, mapping)
        read = _read(offer, runs, chosen, each)
    except (ValueError, OSError) as error:
        raise _refusal(error) from None
    sources = [
        Input(item["id"], item["name"], _relative(folder, project), used)
        for (item, used), folder in zip(read, folders)
    ]
    first = records[0]
    shown = str(first.get("project") or "")
    title, parts = _title(decl, read[0][0]["name"], len(read))
    save = SaveTo(
        project,
        dict(first["user"]) if isinstance(first.get("user"), Mapping) else {},
        shown if names.folder_name(shown) == project.name else project.name,
        name or title,
        sample,
        name_parts=None if name else parts,  # a name given is the name
    )
    run_id = runner.start_analysis(
        ref,
        values,
        inputs=[item for item, _ in read],
        sources=sources,
        save=save,
        by_sample=by_sample,
    )
    if owner is not None:
        for one, mine in each.items():
            if one:
                samples.remember(owner, one, {k: mine[k] for k in fields if k in mine})
        experiment = _fit(runner.plugins, records, None).experiment
        if experiment:
            samples.remember_mapping(owner, experiment, offer.ref, chosen)
    return run_id


# --- links ----------------------------------------------------------------------------


def _id_of(folder: Path) -> str | None:
    try:
        found = read_json(folder / RUN_FILE).get("run")
    except OSError, ValueError, AttributeError:
        return None
    return found if isinstance(found, str) and found else None


def _walk(root: Path):
    """Every run folder under `root` (a run is not searched further), hidden ones left out."""
    for entry in _subfolders(root):
        path = Path(entry.path)
        if is_run(path):
            yield path
        else:
            yield from _walk(path)


def analyses_of(
    run_folder: Path | str, *, within: Path | str | None = None
) -> list[RunSummary]:
    """The analyses that read this run: records whose ``Inputs`` name its id, newest first.

    Looked for among the records of the run's project (its folder's parent), or of `within`
    when given (a user folder finds analyses made from runs of another project).
    """
    folder = Path(run_folder)
    wanted = _id_of(folder)
    if wanted is None:
        return []
    root = Path(within) if within else folder.parent
    found = []
    # the id as a record writes it, with or without \\u escapes
    needles = {json.dumps(wanted, ensure_ascii=a).encode() for a in (True, False)}
    for path in _walk(root):
        try:
            # only a record that holds the id can name it: the rest is not parsed
            text = (path / RUN_FILE).read_bytes()
            if not any(needle in text for needle in needles):
                continue
            record = read_record(path)
            if not isinstance(record.source, Inputs):
                continue
            if any(item.run == wanted for item in record.source.items):
                found.append(_summary(path, record.raw))
        except OSError, ValueError, KeyError, TypeError, AttributeError:
            continue
    found.sort(key=lambda r: (r.started, r.folder.as_posix()), reverse=True)
    return found


@dataclass(frozen=True)
class Resolved:
    """One input of an analysis record, and where its run is now."""

    input: Input
    folder: Path | None
    state: str  # "found", "trashed" or "not found"


def system_trash() -> list[Path]:
    """The folders the system's trash keeps trashed folders in, those that exist here."""
    home = Path.home()
    if sys.platform.startswith("linux"):
        data = os.environ.get("XDG_DATA_HOME")
        base = Path(data) if data and os.path.isabs(data) else home / ".local" / "share"
        found = [base / "Trash" / "files"]
    elif sys.platform == "darwin":
        found = [home / ".Trash"]
    else:  # the Recycle Bin keeps its own names: not looked into
        found = []
    return [path for path in found if path.is_dir()]


def resolve_inputs(
    analysis_folder: Path | str,
    *,
    within: Path | str | None = None,
    trash: Collection[Path | str] | None = None,
) -> list[Resolved]:
    """Where the runs an analysis read are now, by run id, so a rename or a move is followed.

    The folder its record gives (relative to where the analysis is) is tried first, then
    every run under `within` (default: the user's folder it was made in). A run found
    nowhere is ``"trashed"`` when a folder in `trash` (default: the system's) holds it,
    else ``"not found"``.
    """
    folder = Path(analysis_folder)
    record = read_record(folder)
    if not isinstance(record.source, Inputs):
        return []
    project, user = _home(folder, record.raw)
    wanted = {item.run for item in record.source.items}
    located: dict[str, Path] = {}
    for item in record.source.items:
        near = Path(os.path.normpath(project / item.folder))
        if item.folder and is_run(near) and _id_of(near) == item.run:
            located[item.run] = near
    if wanted - located.keys():
        for path in _walk(Path(within) if within else (user or project.parent)):
            found = _id_of(path)
            if found in wanted and found not in located:
                located[found] = path
    lost = wanted - located.keys()
    in_trash: set[str] = set()
    if lost:
        for bin_ in system_trash() if trash is None else [Path(t) for t in trash]:
            for entry in _subfolders(bin_):
                if (found := _id_of(Path(entry.path))) in lost:
                    in_trash.add(found)
    return [
        Resolved(
            item,
            located.get(item.run),
            "found"
            if item.run in located
            else "trashed"
            if item.run in in_trash
            else "not found",
        )
        for item in record.source.items
    ]
