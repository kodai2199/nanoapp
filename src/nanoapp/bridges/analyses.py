"""The analyses bridge: which analyses fit the chosen runs, their form, and running one.

`offer` and `formFor` decide from manifests and records alone (the core's `analyses`), on the window's
thread: no worker starts, and a few runs' `run.json` are all they read. `start` is a job: the core's
`Runner` (no instruments, no instrument) runs the analysis in its own worker process while the window stays
usable; `finished(folder, state, error)` says it ended, and the result is a record like a run's. A job
holds plain data, never the bridge or a QObject.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from nanoapp_core import analyses, copies, samples
from nanoapp_core import plugins as plugins_module
from nanoapp_core.instrument_files import InstrumentSet as CoreInstrumentSet
from nanoapp_core.datafolder import is_run
from nanoapp_core.errors import Refused, StoppedBeforeStart
from nanoapp_core.experiments import check_parameter_specs
from nanoapp_core.plugins import ParamSpec, Plugin
from nanoapp_core.problems import Problem
from nanoapp_core.record import RecordFormatError, read_record
from nanoapp_core.runner import Runner
from nanoapp_core.settings import plugin_folders
from PySide6.QtCore import QObject, QTimer, Signal, Slot

from nanoapp._shipped import shipped_plugins
from nanoapp_core.plotmodel import say
from nanoapp.bridges.base import Bridge, action, one_line, refuse, said, state
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.run.fields import _headings, _parameter, _text, _typed
from nanoapp.bridges.run.form import still_meant
from nanoapp.bridges.runs.common import outcome_of
from nanoapp.bridges.runs.wording import _local
from nanoapp.bridges.shell import Shell

log = logging.getLogger("nanoapp.analyses")

JOIN_WAIT = 10.0  # seconds closing the app waits for an analysis to stop
# The problem of a sample field of one sample among several: "<field>@<sample>".
SEPARATOR = "@"


def _name_of(folder: object) -> str:
    """The name a run folder is known by (the app never says a path)."""
    return Path(str(folder)).name


def _folders(context: AppContext) -> list[Path]:
    """The folders the plugins are looked for in (the Instruments bridge's own)."""
    return plugin_folders(
        context.folders.settings, context.app_root, shipped=shipped_plugins()
    )


def _runner(found: Sequence[Plugin]) -> Runner:
    """The runner of one analysis: an empty instruments, so no instrument is asked."""
    return Runner((), CoreInstrumentSet({}, {}), found=found)


def _single(specs: Sequence[ParamSpec], field: str, text: object) -> object | None:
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
) -> tuple[str, str, dict[str, Any]]:
    """The job: start the analysis, wait for its end, give `(folder, state, error)`, the error
    said (`{}` when there is none).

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
            return str(folder), "stopped", {}
        if stopped.is_set():  # asked while the runs were read: the runner has one now
            runner.stop()
        result = None
        while result is None:
            result = runner.wait(0.1)
        folder = str(result.folder) if result.folder is not None else ""
        return folder, result.state.value, _error_said(result.error)
    finally:
        runner.close()


def _error_said(error: Problem | str | None) -> dict[str, Any]:
    """How a run ended badly, said: a core's problem as it is, a plugin's own text as `error`'s
    detail, `{}` for none."""
    if isinstance(error, Problem):
        return said(error)
    return said(Problem("error", {"detail": error})) if error else {}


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
        "name": say(offer.name, language),
        "plugin": offer.plugin,
        "fits": True,
        "suggested": offer.suggested,
        "lastUsed": offer.last_used,
        "columns": [_column_map(c) for c in offer.columns],
        "problem": {},
    }


def _unfit_map(item: analyses.Unfit, language: str) -> dict[str, Any]:
    return {
        "ref": item.ref,
        "name": say(item.name, language),
        "plugin": item.plugin,
        "fits": False,
        "suggested": False,
        "lastUsed": False,
        "columns": [],
        "problem": said(item.problem),
    }


def _checked(
    specs: Sequence[ParamSpec], values: Mapping[str, Any]
) -> tuple[dict[str, object], dict[str, Problem]]:
    """`(converted, problems)` of the form's `values` (text, switches as bool) by the core's rule.

    A field left empty that is optional is left out; one that is needed stays in (as empty text),
    so the core says it is empty. A field a `when` hides is neither converted nor checked.
    """
    given: dict[str, Any] = {}
    for spec in specs:
        if spec.name not in values:
            continue
        value = values[spec.name]
        if spec.optional and (value is None or str(value).strip() == ""):
            continue
        given[spec.name] = "" if value is None else value
    for spec in specs:
        if spec.name not in given and spec.default is None and not spec.optional:
            given[spec.name] = ""
    return check_parameter_specs(specs, given)


class Analyses(Bridge):
    """Analyses of the chosen runs (`runIds` are run folders, as `Runs.selection` holds them).

    `offer(runIds)` lists every installed analysis: the ones that fit first (suggested, then last used,
    then by name: `{ref, name, plugin, fits, suggested, lastUsed, columns: [{name, unit, optional,
    candidates, pick}]}`), then the ones that do not, each with why (`problem`, said:
    `few-runs`, `many-runs` or `column`). `formFor(ref, runIds)` is the form's
    description: `{ref, name, plugin, count, columns, parameters (the experiment form's, each with
    `sample`: a field remembered per sample), headings, values (text), samples, sampleValues}`; for
    runs of several samples a sample field's value is `{sample: text}`. `check(ref, runIds, values,
    mapping)` is `{ok, problems: {field: said problem}}`; `start(ref, runIds, values, mapping)` runs the
    analysis in a job and `finished(folder, state, error)` says how it ended (`error` is a said problem, `{}` for none;
    `stop()` ends it early).
    The form keeps the plugins it was made from: `formWords`, `check` and `start` use them until
    the next `formFor`, and `check` says under `plugin` why a newer save cannot be read. `pluginsChanged`
    says a plugin was read again or is being read. `uses_plugin(name)`: an analysis of it is going.
    `analysesOf(folder)` and `inputsOf(folder)` are the links of a record. A slot that does not do what
    was asked says `refusedProblem(action, said)`: the core's own problem when it refused (an
    analysis that does not fit the runs says why), else `form-wrong`, `analysis-running`, `stopped`
    or the system's.
    """

    running = state(bool, False)
    finished = Signal(
        str, str, "QVariantMap"
    )  # folder, state, error (a said problem, or {})
    pluginsChanged = Signal()

    def __init__(
        self, context: AppContext, shell: Shell, parent: QObject | None = None
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._runner_now: Runner | None = None
        # ref, runs, offer, their samples, the plugins the offer was made from
        self._form: (
            tuple[str, tuple[str, ...], analyses.Offer, list[str], list[Plugin]] | None
        ) = None
        self._going = ""  # the plugin of the analysis that runs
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
            gone = Refused(Problem("not-found", {"name": _name_of(folder)}))
            if not is_run(folder):
                raise gone
            try:
                records.append(read_record(folder).raw)
            except FileNotFoundError:
                raise gone from None
            except RecordFormatError as error:
                raise Refused(
                    Problem("record-format", {"found": error.found})
                ) from None
            except (OSError, ValueError) as error:
                raise Refused(
                    Problem("unreadable", {"reason": one_line(error)})
                ) from None
        return records

    @action("offer", "QVariantList", result="QVariantList", nothing=[])
    def offer(self, runIds: list) -> list:
        """The installed analyses for `runIds`: those that fit first, then those that do not."""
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

    # the form

    def _offer_of(self, ref: str, run_ids: Sequence[Any]) -> analyses.Offer:
        """The core's offer for `ref` on `run_ids`; the last one asked is kept for `check`
        (with the samples of the runs, `""` for a run with none, in first-seen order)."""
        key = tuple(str(r) for r in run_ids)
        if self._form is not None and self._form[:2] == (ref, key):
            return self._form[2]
        records = self._records(run_ids)
        plugins = self._plugins()
        found = analyses.offer_for(
            plugins, ref, records, user_folder=self._user_folder()
        )
        names = list(dict.fromkeys(str(r.get("sample") or "") for r in records))
        self._form = (ref, key, found, names, plugins)
        return found

    def _samples_of(self) -> list[str]:
        """The samples of the runs of the last offer (`""` for a run with none)."""
        return list(self._form[3]) if self._form is not None else []

    @action("formFor", str, "QVariantList", result="QVariantMap", nothing={})
    def formFor(self, ref: str, runIds: list) -> dict:
        """The form of analysis `ref` on `runIds` ({} when refused), from the plugins as they
        are now."""
        self._form = None
        return self._form_map(ref, runIds)

    @action("formWords", str, "QVariantList", result="QVariantMap", nothing={})
    def formWords(self, ref: str, runIds: list) -> dict:
        """The open form again, in the language now chosen: the same plugins stay under it."""
        return self._form_map(ref, runIds)

    def _form_map(self, ref: str, runIds: list) -> dict:
        offer = self._offer_of(ref, runIds)
        language = self._context.language
        specs = list(offer.decl.parameters)
        fields = analyses.sample_fields(specs)
        values = {s.name: _typed(s, s.default) for s in specs}
        names = [n for n in self._samples_of() if n]
        owner = self._user_folder()
        kept = {n: samples.remembered(owner, n, fields) for n in names} if owner else {}
        if len(names) == 1:
            for field in fields:
                if field in kept[names[0]]:
                    values[field] = _text(kept[names[0]][field])
        elif len(names) > 1:
            for field in fields:
                values[field] = {n: _text(kept.get(n, {}).get(field)) for n in names}
        return {
            "ref": offer.ref,
            "name": say(offer.name, language),
            "plugin": offer.plugin,
            "count": len(runIds),
            "columns": [_column_map(c) for c in offer.columns],
            "parameters": [
                {**_parameter(s, language), "sample": s.name in fields} for s in specs
            ],
            "headings": _headings(specs, (), language),
            "values": values,
            "samples": names,
        }

    @action(
        "pastValues",
        str,
        "QVariantList",
        "QVariantMap",
        result="QVariantMap",
        nothing={},
    )
    def pastValues(self, ref: str, runIds: list, record: dict) -> dict:
        """The settings of a past result (`Runs.analysisWanted`'s `{values, units}`) for the open
        form: only those that still have the same name, type and unit. A sample's own fields are
        what was remembered for it."""
        specs = {
            s.name: s
            for s in self._offer_of(ref, runIds).decl.parameters
            if s.remember != "sample"
        }
        kept = still_meant(record["values"], record["units"], list(specs.values()))
        return {name: _typed(specs[name], value) for name, value in kept.items()}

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
        fields = analyses.sample_fields(specs)
        flat = {k: ("" if isinstance(x, Mapping) else x) for k, x in values.items()}
        converted, found = _checked(specs, flat)
        problems: dict[str, dict[str, Any]] = {
            name: said(problem) for name, problem in found.items()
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
                    problems[f"{field}{SEPARATOR}{sample}"] = said(wrong[field])
        for column in offer.columns:
            chosen = str(mapping.get(column.name) or "")
            if not chosen and not column.optional:
                problems[f"column{SEPARATOR}{column.name}"] = said(
                    Problem("no-column-picked")
                )
            elif chosen and chosen not in column.candidates:
                problems[f"column{SEPARATOR}{column.name}"] = said(
                    Problem("not-a-column", {"column": chosen})
                )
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
        offer = self._offer_of(ref, runIds)
        _, problems = self._problems(offer, values, mapping, self._samples_of())
        newer = self._newer_problem(offer.plugin)
        if newer:
            problems["plugin"] = said(newer)
        return {"ok": not problems, "problems": problems}

    def _newer_problem(self, name: str) -> Problem | None:
        """Why the newest save of the form's plugin cannot be read (R23: Start is off)."""
        for plugin in self._form[4] if self._form is not None else ():
            if plugin.name == name and plugin.home is not None:
                found = copies.shown(plugin.home)
                return found.problem if found is not None else None
        return None

    # running

    @action("start", str, "QVariantList", "QVariantMap", "QVariantMap")
    def start(self, ref: str, runIds: list, values: dict, mapping: dict) -> None:
        """Run analysis `ref` on `runIds` in a job; `finished` says how it ended."""
        if self.running or self._shut:
            refuse("analysis-running")
        offer = self._offer_of(ref, runIds)
        converted, problems = self._problems(offer, values, mapping, self._samples_of())
        if problems:
            refuse("form-wrong")
        newer = self._newer_problem(offer.plugin)
        if newer:
            raise Refused(newer)
        specs = list(offer.decl.parameters)
        fields = analyses.sample_fields(specs)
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
        assert self._form is not None  # `_offer_of` made it
        runner = _runner(self._form[4])
        self._going = offer.plugin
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

    def uses_plugin(self, name: str) -> bool:
        return self.running and name == self._going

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

    def _ended(self, outcome: tuple[str, str, dict[str, Any]]) -> None:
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
        problem = getattr(error, "problem", None)
        if problem is not None and problem.code == "not-a-run":
            # one cause, one wording: the run's name, never its folder
            gone = Problem(
                "not-found", {"name": _name_of(problem.facts.get("folder", ""))}
            )
            raise Refused(gone) from None
        raise error

    # links

    @action("analysesOf", str, result="QVariantList", nothing=[])
    def analysesOf(self, runId: str) -> list:
        """The analysis records that read the run in folder `runId`, newest first."""
        language = self._context.language
        return [
            {
                "folder": str(found.folder),
                "name": found.name,
                "analysis": say(found.experiment, language),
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
