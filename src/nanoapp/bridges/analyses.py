"""The analyses bridge: which analyses fit the chosen runs, their form, and running one.

`offer` and `formFor` decide from manifests and records alone (the core's `analyses`), on the window's
thread: no worker starts, and a few runs' `run.json` are all they read. `start` is a job: the core's
`Runner` (no bench, no instrument) runs the analysis in its own worker process while the window stays
usable; `finished(folder, state, error)` says it ended, and the result is a record like a run's. A job
holds plain data, never the bridge or a QObject.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, NoReturn

from nanoapp_core import analyses, samples
from nanoapp_core import plugins as plugins_module
from nanoapp_core.bench import Bench as CoreBench
from nanoapp_core.datafolder import is_run
from nanoapp_core.errors import Refused, StoppedBeforeStart
from nanoapp_core.experiments import check_parameter_specs
from nanoapp_core.plugins import Plugin
from nanoapp_core.record import RecordFormatError, read_record
from nanoapp_core.runner import Runner
from nanoapp_core.settings import plugin_folders
from PySide6.QtCore import QObject, QTimer, Signal, Slot

from nanoapp._shipped import shipped_plugins
from nanoapp.bridges._text import in_language
from nanoapp.bridges.base import Bridge, action, one_line, refuse, state
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.experiments import _plain
from nanoapp.bridges.run.fields import _groups, _parameter, _text, _typed
from nanoapp.bridges.runs.common import outcome_of
from nanoapp.bridges.runs.wording import _local
from nanoapp.bridges.shell import Shell
from nanoapp_sdk.problem import Problem

log = logging.getLogger("nanoapp.analyses")

JOIN_WAIT = 10.0  # seconds closing the app waits for an analysis to stop
# The problem of a sample field of one sample among several: "<field>@<sample>".
SEPARATOR = "@"
# What makes an analysis not fit the runs, or not exist: told as `not-fit`, the reason in its facts.
NOT_FIT = frozenset(
    {
        "few-runs",
        "many-runs",
        "column",
        "no-runs",
        "plugin-unusable",
        "no-plugin",
        "no-entry",
        "many-entries",
    }
)


def _told(error: Refused) -> tuple[str, str]:
    """The `(code, detail)` a refusal of the core is told as: its code with the facts as JSON
    (the system's own reason as it is for `os-error`); with no code, `("", the sentence)`."""
    facts = error.detail
    if not error.code or not isinstance(facts, Mapping):
        return "", one_line(error)
    if error.code == "os-error":
        return "os-error", one_line(facts.get("reason", ""))
    if (
        error.code == "not-a-run"
    ):  # one cause, one wording: the run's name, never its folder
        return "not-found", json.dumps({"run": _name_of(facts.get("folder", ""))})
    return error.code, json.dumps(dict(facts))


def _name_of(folder: object) -> str:
    """The name a run folder is known by (the app never says a path)."""
    return Path(str(folder)).name


def _unfit(error: Refused) -> NoReturn:
    """The core refuses in a code with its facts (see `_told`), or in a sentence only
    (``not-fit``: the sentence is the detail)."""
    if error.code and not isinstance(error.detail, Mapping):
        raise error  # made here: a code with a plain detail
    code, detail = _told(error)
    if code in NOT_FIT:  # the reason rides in the facts: the code stays `not-fit`
        refuse("not-fit", json.dumps({"code": code, **json.loads(detail)}))
    refuse(code or "not-fit", detail)


def _folders(context: AppContext) -> list[Path]:
    """The folders the plugins are looked for in (the Bench bridge's own)."""
    return plugin_folders(
        context.folders.settings, context.app_root, shipped=shipped_plugins()
    )


def _runner(folders: Sequence[Path]) -> Runner:
    """The runner of one analysis: an empty bench, so no instrument is asked."""
    return Runner(folders, CoreBench({}, {}))


def _single(
    specs: Sequence[Mapping[str, Any]], field: str, text: object
) -> object | None:
    """What `text` is as the value of `field` (None: left empty, or not valid)."""
    return _checked(specs, {field: text})[0].get(field)


def _work(
    runner: Runner,
    ref: str,
    folders: Sequence[Path],
    params: Mapping[str, object],
    mapping: Mapping[str, str],
    owner: Path | None,
    sample_values: Mapping[str, Mapping[str, object | None]],
    stopped: threading.Event,
) -> tuple[str, str, str]:
    """The job: start the analysis, wait for its end, give `(folder, state, error)`.

    `sample_values` is `{sample: {field: value}}`: the core gives each run its own sample's
    values and remembers them (a field left empty is forgotten, the analysis then has no
    value for it). A Stop asked while the runs are still being read ends it unstarted.
    """
    try:
        if stopped.is_set():
            raise StoppedBeforeStart("Stopped before the analysis began.")
        try:
            analyses.run_analysis(
                runner,
                ref,
                folders,
                params,
                mapping,
                user_folder=owner,
                sample_values=sample_values,
            )
        except StoppedBeforeStart:
            # The Stop came once the run's folder was made: the core closed its record as
            # stopped, so it ends as a run does (with its folder), not as a refusal.
            folder = runner.run_folder()
            if folder is None:
                raise
            return str(folder), "stopped", ""
        if stopped.is_set():  # asked while the runs were read: the runner has one now
            runner.stop()
        result = None
        while result is None:
            result = runner.wait(0.1)
        folder = str(result.folder) if result.folder is not None else ""
        return folder, result.state.value, result.error or ""
    finally:
        runner.close()


def _column_map(column: analyses.InputColumn) -> dict[str, Any]:
    return {
        "name": column.name,
        "unit": column.unit,
        "optional": column.optional,
        "candidates": list(column.candidates),
        "pick": column.pick or "",
    }


def _offer_map(offer: analyses.Offer, language: str) -> dict[str, Any]:
    return {
        "ref": offer.ref,
        "name": in_language(offer.name, language),
        "plugin": offer.plugin,
        "fits": True,
        "suggested": offer.suggested,
        "lastUsed": offer.last_used,
        "columns": [_column_map(c) for c in offer.columns],
        "code": "",
        "detail": [],
    }


def _unfit_map(item: analyses.Unfit, language: str) -> dict[str, Any]:
    return {
        "ref": item.ref,
        "name": in_language(item.name, language),
        "plugin": item.plugin,
        "fits": False,
        "suggested": False,
        "lastUsed": False,
        "columns": [],
        "code": item.code,
        "detail": list(item.detail),
    }


def _sample_fields(specs: Sequence[Mapping[str, Any]]) -> list[str]:
    return [str(s["name"]) for s in specs if s.get("remember") == "sample"]


def _checked(
    specs: Sequence[Mapping[str, Any]], values: Mapping[str, Any]
) -> tuple[dict[str, object], dict[str, tuple]]:
    """`(converted, problems)` of the form's `values` (text, switches as bool) by the core's rule.

    A field left empty that is optional is left out; one that is needed stays in (as empty text),
    so the core says it is empty. A field a `when` hides is neither converted nor checked.
    """
    given: dict[str, Any] = {}
    shaped: list[dict[str, Any]] = []
    for spec in specs:
        name = str(spec["name"])
        shaped.append({**spec, "default": spec.get("default")})
        if name not in values:
            continue
        value = values[name]
        if spec.get("optional") and (value is None or str(value).strip() == ""):
            continue
        given[name] = "" if value is None else value
    for spec in specs:
        name = str(spec["name"])
        if name not in given and "default" not in spec and not spec.get("optional"):
            given[name] = ""
    return check_parameter_specs(shaped, given)


class Analyses(Bridge):
    """Analyses of the chosen runs (`runIds` are run folders, as `Runs.selection` holds them).

    `offer(runIds)` lists every installed analysis: the ones that fit first (suggested, then last used,
    then by name: `{ref, name, plugin, fits, suggested, lastUsed, columns: [{name, unit, optional,
    candidates, pick}]}`), then the ones that do not, each with why (`code`: `few-runs`, `many-runs` or
    `column`; `detail`: the count, or the column and its unit). `formFor(ref, runIds)` is the form's
    description: `{ref, name, plugin, count, columns, parameters (the experiment form's, each with
    `sample`: a field remembered per sample), groups, values (text), samples, sampleValues}`; for
    runs of several samples a sample field's value is `{sample: text}`. `check(ref, runIds, values,
    mapping)` is `{ok, problems: {field: {code, detail}}}`; `start(ref, runIds, values, mapping)` runs the
    analysis in a job and `finished(folder, state, error)` says how it ended (`stop()` ends it early).
    `analysesOf(folder)` and `inputsOf(folder)` are the links of a record. A slot that does not do what
    was asked says `refused(action, code, detail)`; codes: `not-found`, `not-fit` (the analysis does not
    fit the runs; detail the core's sentence), `invalid` (a field is wrong), `busy` (one is running),
    `refused` (the runner refused the start; detail its sentence), `failed` (the job broke),
    `not-writable`, `os-error`, `internal`.
    """

    running = state(bool, False)
    finished = Signal(str, str, str)  # folder, state, error

    def __init__(
        self, context: AppContext, shell: Shell, parent: QObject | None = None
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._runner_now: Runner | None = None
        self._form: tuple[str, tuple[str, ...], analyses.Offer, list[str]] | None = None
        self._stopped = threading.Event()  # Stop was asked since the last Start
        self._shut = False

    # reading what fits

    def _user_folder(self) -> Path | None:
        user = self._shell.current_user()
        return user.folder if user is not None else None

    def _plugins(self) -> list[Plugin]:
        return plugins_module.find(_folders(self._context))

    def _records(self, run_ids: Sequence[Any]) -> list[dict[str, Any]]:
        """The records of `run_ids`; refused, in code and facts (see `_told`), for one that is
        not a run (any more: `not-found`), is in another format (`record-format`) or cannot be
        read (`unreadable`)."""
        records = []
        for text in run_ids:
            folder = Path(str(text))
            gone = Refused(Problem("not-found", {"name": {"run": _name_of(folder)}}))
            if not is_run(folder):
                raise gone
            try:
                records.append(read_record(folder).raw)
            except FileNotFoundError:
                raise gone from None
            except RecordFormatError as error:
                raise Refused(
                    str(error), "record-format", {"found": error.found}
                ) from None
            except (OSError, ValueError) as error:
                raise Refused(
                    str(error), "unreadable", {"reason": one_line(error)}
                ) from None
        return records

    @action("offer", "QVariantList", result="QVariantList", nothing=[])
    def offer(self, runIds: list) -> list:
        """The installed analyses for `runIds`: those that fit first, then those that do not."""
        try:
            records = self._records(runIds)
            if not records:
                return []
            found = self._plugins()
            owner = self._user_folder()
            language = self._context.language
            fits = analyses.offers(found, records, user_folder=owner)
            rest = analyses.unfit(found, records, user_folder=owner)
            return [_offer_map(o, language) for o in fits] + [
                _unfit_map(u, language) for u in rest
            ]
        except Refused as error:
            _unfit(error)

    # the form

    def _offer_of(self, ref: str, run_ids: Sequence[Any]) -> analyses.Offer:
        """The core's offer for `ref` on `run_ids`; the last one asked is kept for `check`
        (with the samples of the runs, `""` for a run with none, in first-seen order)."""
        key = tuple(str(r) for r in run_ids)
        if self._form is not None and self._form[:2] == (ref, key):
            return self._form[2]
        records = self._records(run_ids)
        found = analyses.offer_for(
            self._plugins(), ref, records, user_folder=self._user_folder()
        )
        names = list(dict.fromkeys(str(r.get("sample") or "") for r in records))
        self._form = (ref, key, found, names)
        return found

    def _samples_of(self) -> list[str]:
        """The samples of the runs of the last offer (`""` for a run with none)."""
        return list(self._form[3]) if self._form is not None else []

    @action("formFor", str, "QVariantList", result="QVariantMap", nothing={})
    def formFor(self, ref: str, runIds: list) -> dict:
        """The form of analysis `ref` on `runIds` ({} when refused)."""
        try:
            self._form = None
            offer = self._offer_of(ref, runIds)
            language = self._context.language
            specs = list(offer.decl.parameters)
            fields = _sample_fields(specs)
            values = {str(s["name"]): _typed(s, s.get("default")) for s in specs}
            names = [n for n in self._samples_of() if n]
            owner = self._user_folder()
            kept = {n: samples.remembered(owner, n) for n in names} if owner else {}
            if len(names) == 1:
                for field in fields:
                    if field in kept[names[0]]:
                        values[field] = _text(kept[names[0]][field])
            elif len(names) > 1:
                for field in fields:
                    values[field] = {
                        n: _text(kept.get(n, {}).get(field)) for n in names
                    }
            return {
                "ref": offer.ref,
                "name": in_language(offer.name, language),
                "plugin": offer.plugin,
                "count": len(runIds),
                "columns": [_column_map(c) for c in offer.columns],
                "parameters": [
                    {**_parameter(s, language), "sample": str(s["name"]) in fields}
                    for s in specs
                ],
                "groups": _groups(specs, (), language),
                "values": values,
                "samples": names,
            }
        except Refused as error:
            _unfit(error)

    def _problems(
        self,
        offer: analyses.Offer,
        values: Mapping[str, Any],
        mapping: Mapping[str, Any],
        samples_of: Sequence[str] = (),
    ) -> tuple[dict[str, object], dict[str, dict[str, Any]]]:
        """`(converted values, problems)`: what a field holds that is wrong, a column not chosen.

        A sample field of several samples is a `{sample: text}` map and is checked for each of
        `samples_of` (a sample with no text counts as empty): no value stands for another.
        """
        specs = list(offer.decl.parameters)
        fields = _sample_fields(specs)
        flat = {k: ("" if isinstance(x, Mapping) else x) for k, x in values.items()}
        converted, found = _checked(specs, flat)
        problems: dict[str, dict[str, Any]] = {
            name: {"code": code, "detail": _plain(detail)}
            for name, (code, detail) in found.items()
        }
        for field in fields:
            each = values.get(field)
            if not isinstance(each, Mapping):
                continue
            problems.pop(field, None)
            for sample in (n for n in samples_of if n):
                text = each.get(sample, "")
                _, wrong = _checked(specs, {**flat, field: text})
                if field in wrong:
                    code, detail = wrong[field]
                    problems[f"{field}{SEPARATOR}{sample}"] = {
                        "code": code,
                        "detail": _plain(detail),
                    }
        for column in offer.columns:
            chosen = str(mapping.get(column.name) or "")
            if not chosen and not column.optional:
                problems[f"column{SEPARATOR}{column.name}"] = {
                    "code": "empty",
                    "detail": [],
                }
            elif chosen and chosen not in column.candidates:
                problems[f"column{SEPARATOR}{column.name}"] = {
                    "code": "not-a-column",
                    "detail": [chosen],
                }
        return converted, problems

    @action(
        "check",
        str,
        "QVariantList",
        "QVariantMap",
        "QVariantMap",
        result="QVariantMap",
        nothing={"ok": False, "problems": {}},
    )
    def check(self, ref: str, runIds: list, values: dict, mapping: dict) -> dict:
        """`{ok, problems}` of the form as filled; Start is allowed while `ok`."""
        try:
            offer = self._offer_of(ref, runIds)
            _, problems = self._problems(offer, values, mapping, self._samples_of())
            return {"ok": not problems, "problems": problems}
        except Refused as error:
            _unfit(error)

    # running

    @action("start", str, "QVariantList", "QVariantMap", "QVariantMap")
    def start(self, ref: str, runIds: list, values: dict, mapping: dict) -> None:
        """Run analysis `ref` on `runIds` in a job; `finished` says how it ended."""
        try:
            if self.running or self._shut:
                refuse("busy")
            offer = self._offer_of(ref, runIds)
            converted, problems = self._problems(
                offer, values, mapping, self._samples_of()
            )
            if problems:
                refuse("invalid", next(iter(problems)))
            specs = list(offer.decl.parameters)
            fields = _sample_fields(specs)
            owner = self._user_folder()
            sample_values: dict[str, dict[str, object | None]] = {
                name: {} for name in self._samples_of()
            }
            for field in fields:
                each = values.get(field)
                for sample, mine in sample_values.items():
                    text = each.get(sample, "") if isinstance(each, Mapping) else each
                    if isinstance(each, Mapping) and not sample:
                        continue  # a run with no sample has no card to fill
                    mine[field] = _single(specs, field, text)
            params = {
                k: v for k, v in converted.items() if v is not None and k not in fields
            }
            folders = [Path(str(r)) for r in runIds]
            runner = _runner(_folders(self._context))
        except Refused as error:
            _unfit(error)
        self._runner_now = runner
        self._stopped.clear()
        self.running = True
        chosen = {str(k): str(v) for k, v in mapping.items() if v}
        self.launch(
            "start",
            lambda: _work(
                runner,
                ref,
                folders,
                params,
                chosen,
                owner,
                sample_values,
                self._stopped,
            ),
            self._ended,
            self._broke,
        )

    @Slot()
    def stop(self) -> None:
        """Stop the analysis that is running (also while it still reads the runs)."""
        if not self.running:
            return
        self._stopped.set()
        self._push_stop()

    def _push_stop(self) -> None:
        """Ask the runner to stop; until it takes it (it has none while the runs are read) ask
        again every 100 ms, until the job ends. The job itself ends unstarted when it sees it."""
        runner = self._runner_now
        if runner is None or not self.running:
            return
        if not runner.stop() and not self._shut:
            QTimer.singleShot(100, self._push_stop)

    def _ended(self, outcome: tuple[str, str, str]) -> None:
        self._runner_now = None
        self.running = False
        if not self._shut:
            self.finished.emit(*outcome)

    def _broke(self, error: BaseException) -> None:
        self._runner_now = None
        self.running = False
        if self._shut:
            return
        if isinstance(error, StoppedBeforeStart):
            refuse("stopped")
        if isinstance(error, Refused):
            code, detail = _told(error)
            refuse(code or "refused", detail)
        if isinstance(error, OSError):
            raise error
        log.error("The analysis job broke: %s", error)
        refuse("failed", one_line(error))

    # links

    @action("analysesOf", str, result="QVariantList", nothing=[])
    def analysesOf(self, runId: str) -> list:
        """The analysis records that read the run in folder `runId`, newest first."""
        language = self._context.language
        return [
            {
                "folder": str(found.folder),
                "name": found.name,
                "analysis": in_language(found.experiment, language),
                "when": _local(found.started),
                "outcome": outcome_of(found.state),
            }
            for found in analyses.analyses_of(runId, within=self._user_folder())
        ]

    @action("inputsOf", str, result="QVariantList", nothing=[])
    def inputsOf(self, runId: str) -> list:
        """The runs the analysis record in folder `runId` read: `{id, name, folder, state}`, state
        `found`, `trashed` or `not found`; `folder` is where the run is now (empty when not found)."""
        return [
            {
                "id": item.input.run,
                "name": item.input.name,
                "folder": str(item.folder) if item.folder is not None else "",
                "state": item.state,
                "columns": dict(item.input.columns),
            }
            for item in analyses.resolve_inputs(runId, within=self._user_folder())
        ]

    # end

    def shutdown(self) -> None:
        """Stop the analysis that runs and wait for the job (the app is quitting)."""
        self._shut = True
        self.stop()
        if self.join_launches(JOIN_WAIT):
            log.error("An analysis job did not end in %s seconds", JOIN_WAIT)
        self.drop_launches()

    def release(self) -> None:
        """Cut what this bridge keeps to itself, after `shutdown()`."""
        self._shut = True
        self.drop_launches()
        self._form = None
        self._runner_now = None
