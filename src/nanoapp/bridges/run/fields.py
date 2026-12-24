"""The form's data as the page shows it: parameters, roles and picks as maps, and what a form keeps."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from dataclasses import dataclass, field
from typing import Any

from PySide6.QtQml import QJSValue

from nanoapp_core.experiments import (
    Offer,
    check_parameter_specs,
)
from nanoapp_core.formcheck import Pick
from nanoapp_core.plugins import (
    ExperimentSpec,
    ParamSpec,
    RoleSpec,
    When,
    find_experiment,
)
from nanoapp_core.problems import Problem

from nanoapp_core.plotmodel import say
from nanoapp.bridges._text import column_label, heading_name
from nanoapp.bridges.experiments import _kind_label
from nanoapp.bridges.run import layout
from nanoapp.bridges.run.files import _is_file
from nanoapp_core.plotmodel import MapSpec, plot_spec
from nanoapp.plot import title_parts


def _text(value: object) -> str:
    """A number as a person would type it."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if math.isfinite(value) and value == int(value) and abs(value) < 1e15:
            return str(int(value))
        return repr(value)
    return "" if value is None else str(value)


def _kind(spec: ParamSpec) -> str:
    if spec.type == "file":
        return "file"
    if spec.type.startswith("list["):
        return "multi"
    if spec.choices:
        return "choice"
    return {"float": "number", "int": "integer", "bool": "switch"}.get(
        spec.type, "text"
    )


def _typed(spec: ParamSpec, value: object) -> object:
    """What a field holds for `value`: a bool for a switch, else text."""
    if _kind(spec) == "file":  # a read file's value, or none: never text
        return dict(value) if _is_file(value) else None
    if _kind(spec) == "switch":
        return bool(value)
    if _kind(spec) == "multi":
        if isinstance(value, QJSValue):  # a list typed in QML
            value = value.toVariant()
        # the ticked choices as the core takes them, in the choices' order; one that is none
        # of them stays last, for the core to refuse
        given = list(value) if isinstance(value, (list, tuple)) else []
        known = {_text(c): c for c in spec.choices or ()}
        ticked = {_text(v) for v in given}
        return [c for t, c in known.items() if t in ticked] + [
            v for v in given if _text(v) not in known
        ]
    return value if isinstance(value, str) else _text(value)


def _choice_labels(spec: ParamSpec, language: str) -> list[str]:
    """The labels of a choice's values in the app's language, aligned with `choices`; a value
    with no label shows its text."""
    given = spec.choice_labels or {}
    return [say(given.get(_text(c)), language) or _text(c) for c in spec.choices or ()]


def _unshown(offer: Offer, form: _Form) -> list[str]:
    """The fields a file fills in that show nothing yet: the file has not been read, or its hook says not."""
    hidden = []
    for s in offer.parameters:
        if s.from_file and s.from_file != s.name:
            answered = form.answers.get(s.from_file)
            if answered is None or not answered.get(s.name, {}).get("shown", True):
                hidden.append(s.name)
    return hidden


def _parameter(
    spec: ParamSpec, language: str, answer: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    found: dict[str, Any] = {
        "name": spec.name,
        "label": say(spec.label, language) or spec.name,
        "help": say(spec.help, language),
        "kind": _kind(spec),
        "unit": spec.unit or "",
        "min": spec.min,
        "max": spec.max,
        "slider": spec.slider or "",
        "step": spec.step or 0,
        "choices": [_text(c) for c in spec.choices or ()],
        "choiceLabels": _choice_labels(spec, language),
        "default": _typed(spec, spec.default),
        "heading": heading_name(spec.heading),
        "when": _when(spec.when),
        "line": spec.line,
    }
    found["fromFile"] = bool(spec.from_file)
    if answer and answer.get("choices"):  # the file's own choices
        found["kind"] = "choice"
        found["choices"] = found["choiceLabels"] = [_text(c) for c in answer["choices"]]
    found["segmented"] = found["kind"] == "choice" and layout.segmented(found)
    if found["kind"] == "file":
        found["suffixes"] = list(spec.suffixes or ())
        found["maxKb"] = spec.max_kb
    return found


def _when(when: When | None) -> dict[str, Any] | None:
    if when is None:
        return None
    return {"name": when.name, "values": list(when.values)}


def _decls(offer: Offer, spec: ExperimentSpec | None) -> tuple[RoleSpec, ...]:
    """The roles of `offer` as its manifest declares them; the offer's (name, kind) when the
    manifest is not at hand."""
    if spec is not None:
        return spec.roles
    return tuple(RoleSpec(name, kind, ()) for name, kind in offer.roles)


@lru_cache(maxsize=32)  # a copy never changes; rows are built on the window's thread
def copy_spec(copy: Path, ref: str) -> ExperimentSpec | None:
    """The experiment `ref` as the copy in `copy` declares it, or None."""
    found = find_experiment((), ref, copy)
    return found[1].spec if found else None


def spec_of(experiments: Any, offer: Offer) -> ExperimentSpec | None:
    """The manifest spec that goes with `offer`: its copy's, so the roles and settings shown
    are the ones its request runs; a plugin that is not copied has the one read beside it."""
    if offer.copy is not None:
        return copy_spec(offer.copy, offer.ref)
    return experiments.spec(offer.ref)


def _base(name: str) -> str:
    return name.partition("[")[0]


def _channels(
    instruments: Sequence[Mapping[str, Any]], role: str
) -> list[dict[str, Any]]:
    """The channels the instruments have for `role`, in instruments order: bound and usable ones only (the form
    never offers a channel the instruments have not limited or cannot reach)."""
    return [
        {
            "channel": str(entry["channel"]),
            "keep_only": bool(entry.get("keepOnly")),
            "at_ends": tuple(str(e) for e in entry.get("atEnds") or ()),
        }
        for entry in instruments
        if (entry.get("role") or _base(str(entry.get("name")))) == role
        and entry.get("channel")
        and not entry.get("missingCode")
    ]


def _at_ends(
    decl: RoleSpec, keep_only: bool, kind_at_ends: Sequence[str] = ()
) -> list[str]:
    """The at_end values the role allows that the instruments' kind allows; the first is the default."""
    if decl.at_end is not None:
        base = decl.at_end
    else:
        base = tuple(kind_at_ends) or ("zero", "keep")
    return [e for e in base if e == "keep" or not keep_only]


def _offered(
    decl: RoleSpec, instruments: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    return [
        {
            "channel": found["channel"],
            "instrument": found["channel"].partition(":")[0],
            "label": found["channel"],
            "atEnds": _at_ends(decl, found["keep_only"], found["at_ends"]),
        }
        for found in _channels(instruments, decl.name)
    ]


def _role_map(
    decl: RoleSpec,
    instruments: Sequence[Mapping[str, Any]],
    language: str,
    labels: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """A role of the form; `labels` are the offer's kind labels, so a role with no channel
    still names its kind ("Add a source meter", never the kind's code name)."""
    offered = _offered(decl, instruments)
    base = decl.at_end if decl.at_end is not None else ("zero", "keep")
    at_ends = (
        list(dict.fromkeys(e for o in offered for e in o["atEnds"]))
        if offered
        else list(base)
    )
    low, high = {"one": (1, 1), "optional": (0, 1)}.get(
        decl.shape, (decl.min, decl.max)
    )
    return {
        "name": decl.name,
        "label": say(decl.label, language) or decl.name,
        "kind": decl.kind,
        "kindLabel": _kind_label(decl.kind, language, labels),
        "shape": decl.shape,
        "min": low,
        "max": high,
        "atEnds": at_ends,
        "settings": [_parameter(spec, language) for spec in decl.settings],
        "offered": offered,
    }


def _headings(
    parameters: Sequence[ParamSpec],
    decls: Sequence[RoleSpec],
    language: str,
) -> list[dict[str, Any]]:
    """The headings of the form in declared order (parameters first); a heading starts open
    unless the author's specs flag it `"folded": true`."""
    found: dict[str, Any] = {}
    folded: dict[str, bool] = {}
    for spec in (*parameters, *(s for decl in decls for s in decl.settings)):
        name = heading_name(spec.heading)
        if name and name not in found:
            found[name] = say(spec.heading, language) or name
        if name and spec.folded:
            folded[name] = True
    return [
        {"name": name, "label": label, "folded": folded.get(name, False)}
        for name, label in found.items()
    ]


def _experiment_map(
    offer: Offer,
    language: str,
    found: ExperimentSpec | None = None,
    instruments: Sequence[Mapping[str, Any]] = (),
    answers: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    answers = answers or {}
    plots: list[dict[str, Any]] = []
    names: dict[str, None] = {}
    for plot in offer.plots:
        spec = plot_spec(plot)
        if spec is None:
            continue
        if isinstance(spec, MapSpec):
            ys, by, z, log_x, log_y = [spec.y], None, spec.z, False, False
        else:
            ys, by, z, log_x, log_y = spec.ys, spec.by, None, spec.log_x, spec.log_y
        plots.append(
            {
                "kind": "map" if isinstance(spec, MapSpec) else "lines",
                "x": spec.x,
                "y": ys[0],  # the first y: what the idle placeholder reads
                "ys": list(ys),
                "by": by,
                "z": z,
                "logX": log_x,
                "logY": log_y,
                **title_parts(
                    spec,
                    lambda n: column_label(offer.column_labels, n, language),
                    language,
                ),
            }
        )
        names.update(
            dict.fromkeys([spec.x, *ys, *([by] if by else []), *([z] if z else [])])
        )
    decls = _decls(offer, found)
    return {
        "ref": offer.ref,
        "name": say(offer.name, language),
        "plugin": offer.plugin,
        "parameters": [
            _parameter(
                spec, language, answers.get(spec.from_file or "", {}).get(spec.name)
            )
            for spec in offer.parameters
        ],
        "roles": [
            _role_map(decl, instruments, language, offer.kind_labels) for decl in decls
        ],
        "confirms": bool(found and found.confirm),
        "plans": bool(found and found.plan),
        "headings": _headings(offer.parameters, decls, language),
        "plots": plots,
        # the plots' columns by id, named in the language (the plugin gives no label)
        "columns": {
            name: column_label(offer.column_labels, name, language) for name in names
        },
    }


def keep_typed(
    old: Sequence[ParamSpec], new: Sequence[ParamSpec], values: Mapping
) -> dict:
    """The `values` that may stay when `old` becomes `new`: name, type and unit match. A number
    is never converted: anything else takes the new default."""
    was = {s.name: (s.type, s.unit or "") for s in old}
    now = {s.name: (s.type, s.unit or "") for s in new}
    return {n: v for n, v in values.items() if n in now and was.get(n) == now[n]}


def _defaults(offer: Offer) -> dict[str, object]:
    return {s.name: _typed(s, s.default) for s in offer.parameters}


def notes_of(form: _Form, language: str) -> dict[str, str]:
    """The notes under the fields, `{field: text}` in the app's language: the hooks' of the files,
    then the check's (which wins on the same field). An empty note shows nothing."""
    given: dict[str, Any] = {}
    for notes in (*form.file_notes.values(), form.check_notes):
        given.update(notes)
    return {n: t for n, t in ((n, say(v, language)) for n, v in given.items()) if t}


@dataclass
class _Form:
    """What is typed for one experiment."""

    values: dict[str, object]
    # the description the values were typed under
    specs: tuple[ParamSpec, ...] = ()
    decls: tuple[RoleSpec, ...] = ()
    copy: Path | None = None
    name: str = ""
    sample: str = ""
    notes: str = ""
    touched: bool = (
        False  # a person changed something: the last parameters no longer replace it
    )
    read: bool = False  # the last parameters were asked for
    # the picks of the instrument roles (None: not made yet), whether a person made one, the
    # channels a request put back named that the instruments no longer has, and what the last check said
    # of the layout and of the plugin
    picks: dict[str, list[_Pick]] | None = None
    picked: bool = False
    dropped: dict[str, list[str]] = field(default_factory=dict)
    columns: list[dict[str, str]] = field(default_factory=list)
    error: dict[str, Any] | None = None
    # file parameters (F7): what the disk said when each was read (mtime_ns, size), the ones it
    # has changed since, and why the last pick of one was refused (`{code, detail}`)
    disk: dict[str, tuple[int, int]] = field(default_factory=dict)
    changed: set[str] = field(default_factory=set)
    file_problems: dict[str, dict[str, Any]] = field(default_factory=dict)
    # a file's hook (M9.2): what it answered per file, then per member ({choices, shown}), and per
    # file the (sha read, request answered) of its last answer (see `RunFiles.owed`)
    answers: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    keys: dict[str, tuple[str, str]] = field(default_factory=dict)
    # the notes under fields (M9.2 G4), as the plugin gave them (text or one text per language):
    # the last check's, and each file's hook's; an answer replaces its own, a busy check none
    check_notes: dict[str, Any] = field(default_factory=dict)
    file_notes: dict[str, dict[str, Any]] = field(default_factory=dict)

    def forget_files(self) -> None:
        self.answers.clear()
        self.file_notes.clear()
        self.keys.clear()
        self.disk.clear()
        self.changed.clear()
        self.file_problems.clear()


@dataclass
class _Pick:
    """One channel picked for a role: its settings as typed, and its at_end."""

    channel: str
    settings: dict[str, object]
    at_end: str | None  # None: the core chooses, until the person picks one

    def shown(self, default: str = "zero") -> dict[str, Any]:
        """`default` is the at_end the core would use for it (`atEndDefault`)."""
        return {
            "channel": self.channel,
            "settings": dict(self.settings),
            "atEnd": self.at_end,
            "atEndDefault": default,
        }


def _at_end_default(decl: RoleSpec | None, offered: Mapping[str, Any] | None) -> str:
    """The at_end the core uses for a pick that names none: the role's first declared one, else
    the kind's (the first the channel allows), else "zero"."""
    at_ends = offered["atEnds"] if offered is not None else ()
    if at_ends:
        return str(at_ends[0])
    return str(decl.at_end[0]) if decl is not None and decl.at_end else "zero"


def _defaults_of(specs: Sequence[ParamSpec]) -> dict[str, object]:
    return {s.name: _typed(s, s.default) for s in specs}


def _hidden_in(
    specs: Sequence[ParamSpec], values: Mapping[str, object]
) -> tuple[dict[str, object], Mapping[str, Problem], list[str]]:
    """`(converted, problems, hidden names)` of `values` against `specs` by the core's own rule: a
    field its `when` hides is neither converted nor checked."""
    converted, problems = check_parameter_specs(list(specs), dict(values))
    hidden = [
        s.name for s in specs if s.name not in converted and s.name not in problems
    ]
    return converted, problems, hidden


def _field(decl: RoleSpec, index: int) -> str:
    """What the SDK calls a pick: `sources[1]`, or `gate` for a role of one."""
    return f"{decl.name}[{index}]" if decl.shape == "list" else decl.name


def _native(decl: RoleSpec, pick: _Pick) -> Pick:
    """The core's pick: settings its `when` hides left out, numbers as numbers; a text that is no
    number goes on as typed, for the core to say so on its field."""
    converted, problems, _ = _hidden_in(decl.settings, pick.settings)
    settings = dict(converted)
    for name in problems:
        if name in pick.settings:
            settings[name] = pick.settings[name]
    return Pick(pick.channel, settings, pick.at_end or None)


def _picks_asked(roles: Mapping[str, Any]) -> dict[str, tuple[Pick, ...]]:
    """A record's roles as the form's picks shape (role -> [{channel, settings, atEnd}])
    come, as the request's picks `_put_back` takes."""
    found: dict[str, tuple[Pick, ...]] = {}
    for role, items in roles.items():
        found[str(role)] = tuple(
            Pick(
                str(item["channel"]),
                dict(item.get("settings") or {}),
                item.get("atEnd") or None,
            )
            for item in items or ()
            if isinstance(item, Mapping) and "channel" in item
        )
    return found
