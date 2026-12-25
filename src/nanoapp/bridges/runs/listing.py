"""The list of runs: a row, the text a filter looks in, and the read that makes both off the window's thread."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from pathlib import Path
from typing import Any

from nanoapp_core import tidy
from nanoapp_core.plugins import ParamSpec
from nanoapp_core.datafolder import (
    DataFolder,
    RunSummary,
    User,
)

from nanoapp_core.plotmodel import say
from nanoapp_core.store import resolved
from nanoapp.bridges._text import analysis_name, every_text
from nanoapp.bridges.finder import fold_words
from nanoapp.bridges.runs.common import _WORD, dotted, outcome_of
from nanoapp_core.record import is_going
from nanoapp.bridges.runs.wording import (
    Choices,
    _analysis_labels,
    _choice_label,
    _choice_texts,
    _choice_words,
    _duration_text,
    _entry_specs,
    _first_line,
    _labelled,
    _labels_of,
    _local,
    _shown,
    _tags,
    _value_and_unit,
    _value_text,
)


def _going(rows: Sequence[Mapping[str, Any]]) -> set[Path]:
    """The folders of the rows that say a run goes (their record said so, and it was active)."""
    return {
        resolved(Path(row["folder"])) for row in rows if row["outcome"] == "running"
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
    if state == "running" and not is_going(summary.folder, active):
        outcome = "interrupted"  # left running by an app that ended: the core completes it on opening
    else:
        outcome = outcome_of(state)
    labels = declared.get(_labels_of(summary, language)) or {}
    words = choices.get(_labels_of(summary, language)) or {}
    listed = {name: (name, value, unit) for name, value, unit in summary.parameters}
    chosen = [listed[name] for name in summary.in_name if name in listed]
    chosen = chosen or list(summary.parameters[:2])
    return {
        "folder": str(summary.folder),
        "project": summary.folder.parent.name,
        "when": summary.started,
        "experiment": say(summary.experiment, language),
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
        "outcome": outcome,
        "tags": _tags(
            summary.safe, summary.not_safe, summary.simulated, summary.no_limits
        ),
        "notes": _first_line(summary.notes),
        "series": dict(
            summary.series or {}
        ),  # the series the run was made in, {} for a single run
        "notesAll": summary.notes,  # whole of them, for Edit details from the list
    }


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
    text = "\n".join(texts)
    return tuple(dict.fromkeys(fold_words(f"{text}\n{dotted(text)}", _WORD)))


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
    list[tuple[Any, list[ParamSpec]]],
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
