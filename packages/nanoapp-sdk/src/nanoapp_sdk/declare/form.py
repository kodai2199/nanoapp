"""The form an experiment's ``check``, ``layout``, ``confirm`` and ``plan`` see. Private.

``build_form`` turns parameter values and the picked channels (plain data, as they come
over the wire) into a ``Form``; ``run_check``, ``run_layout``, ``run_confirm`` and ``run_plan`` call the
author's functions on it and check what they return. A mistake in what the author wrote
comes out as ``PluginError`` (carrying a ``RunError`` that points at the author's file and
line); a value that does not fit the declaration is a ``ParameterError`` naming it.

Picked channels, ``roles`` of ``build_form``: ``{role: None | pick | [pick, ...]}`` where a
pick is ``{"channel": text, "kind": text, "settings": {...}}``.

Example:

    >>> from nanoapp_sdk import Param, Roles, experiment, kinds
    >>> from nanoapp_sdk.declare.form import build_form
    >>> @experiment(name="Pair", columns={"x": "V"})
    ... def pair(run, outs: list[kinds.SourceMeter] = Roles(max=2), top: float = Param(1.0)):
    ...     pass
    >>> form = build_form(
    ...     pair.__nanoapp__, {"top": 2}, {"outs": [{"channel": "A:1", "kind": "SourceMeter"}]}
    ... )
    >>> form.top, form.outs[0].channel, form.outs[0].field(), form.field("top")
    (2.0, 'A:1', 'outs[0]', 'top')
"""

from __future__ import annotations

import inspect
import math
from types import MappingProxyType

from nanoapp_sdk._text import check_text
from nanoapp_sdk.errors import DeclarationError, ParameterError
from nanoapp_sdk.declare.experiment import (
    Layout,
    LayoutError,
    _check_columns,
    _check_plots,
    log_columns_of,
)
from nanoapp_sdk.declare.params import FromFile, Noted
from nanoapp_sdk.values import convert_values, sentences


class PluginError(Exception):
    """The author's code failed or returned something unusable.

    ``error`` is a ``RunError``: type, message, and the author's own file and line.
    """

    def __init__(self, error):
        super().__init__(error.message)
        self.error = error


class Pick:
    """One picked channel of a role: ``role``, ``index`` (None for a single role),
    ``channel`` and ``kind`` (text) and ``settings`` (a ``Settings`` object, or None)
    and ``at_end`` ("zero" or "keep": how the run leaves the channel; the pick's own, else
    its role's first at_end value) and ``limits`` (a read-only mapping: the channel's limits, ``{}`` if none).

    Three more facts are read-only and known without connecting: ``model`` (the driver's declared
    name, ``None`` if unknown), ``label`` (the channel as the user's Connections card names it,
    ``smu1 · a — back gate``, never an address; ``None`` if the core gave none) and ``switches`` (``{key: {"label": {"en", "it"}, "on": bool}}``:
    the switches the channel's driver declares, and whether each is on in this run).
    """

    def __init__(
        self,
        role,
        index,
        channel,
        kind,
        settings,
        fields=(),
        at_end="zero",
        limits=None,
        model=None,
        switches=None,
        label=None,
    ):
        self.role = role
        self.index = index
        self.channel = channel
        self.kind = kind
        self.settings = settings
        self.at_end = at_end
        self.limits = MappingProxyType(dict(limits or {}))
        self.model = model
        self.label = label
        self.switches = MappingProxyType(
            {
                key: MappingProxyType(
                    {"label": MappingProxyType(dict(item["label"])), "on": item["on"]}
                )
                for key, item in (switches or {}).items()
            }
        )
        self._fields = tuple(fields)

    def field(self, setting: str | None = None) -> str:
        """The field key of this pick, or of one of its settings (``KeyError`` if none)."""
        base = self.role if self.index is None else f"{self.role}[{self.index}]"
        if setting is None:
            return base
        if setting not in self._fields:
            raise KeyError(
                f"'{base}' has no setting '{setting}'; "
                f"its settings are: {', '.join(self._fields) or 'none'}"
            )
        return f"{base}.{setting}"

    def __repr__(self):
        return f"Pick({self.field()!r}, {self.channel!r}, {self.kind!r})"


class Form:
    """The parameters and the picked channels, by name: ``form.top``, ``form.sources[0]``.

    A parameter hidden by its ``when`` is None; a file parameter is a ``File``. A role is a
    ``Pick`` (single), a ``Pick`` or None (optional) or a list of ``Pick``s (list).
    ``field(name)`` is the key to give ``check`` for a parameter or a role.
    """

    def __init__(self, values: dict, roles: dict, hidden=()):
        self._values = {**values, **roles}
        self._keys = set(self._values)
        self._hidden = set(hidden)  # fields the form does not show: no problem on them
        for entry in roles.values():
            for one in entry if isinstance(entry, list) else [entry]:
                if one is not None:
                    shown = getattr(one.settings, "__dict__", {})
                    self._hidden.update(
                        one.field(s) for s in one._fields if s not in shown
                    )
                    self._keys.update(
                        [one.field(), *(one.field(s) for s in one._fields)]
                    )

    def __getattr__(self, name):
        values = self.__dict__.get("_values", {})
        if name in values:
            return values[name]
        raise AttributeError(
            f"the form has no '{name}'; its names are: {', '.join(values) or 'none'}"
        )

    def field(self, name: str) -> str:
        """The field key of a parameter or role; ``KeyError`` for another name."""
        if name not in self._values:
            raise KeyError(
                f"no parameter or instrument '{name}'; "
                f"the names are: {', '.join(self._values) or 'none'}"
            )
        return name


def settings_class(decl, name: str):
    """The ``Settings`` subclass the role ``name`` carries (its ``each``), or None."""
    try:
        default = inspect.signature(decl.func).parameters[name].default
    except (KeyError, TypeError, ValueError):
        return None
    return getattr(default, "each", None)


def _refuse(message: str, field: str | None):
    """A ``ParameterError`` that says which field of the form it is about (``.field``)."""
    error = ParameterError(message)
    error.field = field
    return error


def _settings(decl, role, given, label: str) -> tuple:
    """``(settings, [(field, message)])`` for one pick: the object, or every fault."""
    each = settings_class(decl, role.name) if role.settings else None
    if each is None:
        if given:
            return None, [
                (
                    label,
                    f"'{label}': the instrument takes no settings; got {', '.join(given)}",
                )
            ]
        return None, []
    if given is not None and not isinstance(given, dict):
        return None, [(label, f"'{label}': settings must be an object; got {given!r}")]
    given = given or {}
    names = [s.name for s in role.settings]
    found = sentences(
        role.settings, given, convert_values(role.settings, given, form=False)[1]
    )
    if found:
        return None, [
            (
                label if name not in names else f"{label}.{name}",
                f"'{label}': {message}",
            )  # an unknown setting has no field of its own: the pick is at fault
            for name, message in found
        ]
    try:
        return each.from_values(given), []
    except ParameterError as error:
        return None, [(label, f"'{label}': {error}")]


def role_settings(decl, role, given, label: str):
    """The checked ``Settings`` object of one pick, or None for a role without settings.

    ``given`` is the plain dict of the pick (or None); ``label`` names the pick in messages.
    A refusal carries ``.field``: ``label``, or ``label.setting`` for a setting at fault.
    """
    settings, problems = _settings(decl, role, given, label)
    if problems:
        field, message = problems[0]
        raise _refuse(message, field)
    return settings


def collect_form(decl, values, roles) -> tuple:
    """``(form, problems)`` for the offered parameters and picks; ``problems`` is every fault.

    ``problems`` is ``[{"field", "message"}]``: parameters first, then roles, each in the
    order of the declaration; ``field`` is "" for ``values`` or ``roles`` that is not an
    object. ``form`` is None when a parameter is at fault (or ``values``/``roles`` is not
    an object); when only picks are, it is a ``Form`` without them: a required role not
    picked is None and a bad pick is left out of its list, so ``layout`` can still be tried.
    """
    problems: list = []

    def add(field, message):
        problems.append({"field": field or "", "message": message})

    given = {} if values is None else values
    if not isinstance(given, dict):
        add(None, "'params' must be an object")
    chosen = {} if roles is None else roles
    if not isinstance(chosen, dict):
        add(None, "'roles' must be an object")
    if problems:
        return None, problems
    checked, bad = convert_values(decl.spec.parameters, given, form=False)
    found = sentences(decl.spec.parameters, given, bad)
    for name, message in found:
        add(name, message)
    names = [role.name for role in decl.spec.roles]
    for key in chosen:
        if key not in names:
            add(
                key,
                f"'{key}' is not an instrument of this experiment; "
                f"its instruments are: {', '.join(names) or 'none'}",
            )
    picks = {
        role.name: _picks(decl, role, chosen.get(role.name), add)
        for role in decl.spec.roles
    }
    if found:
        return None, problems
    parameters = {p.name: checked.get(p.name) for p in decl.spec.parameters}
    hidden = [p.name for p in decl.spec.parameters if p.name not in checked]
    return Form(parameters, picks, hidden), problems


def build_form(decl, values: dict | None, roles: dict | None) -> Form:
    """The ``Form`` of ``decl`` for these parameter values and picked channels.

    ``values`` are checked like a run's (``fill_values``: defaults fill in, a hidden
    parameter is left out). Refused with a ``ParameterError`` naming the first fault: a role
    that does not exist, a required one not picked, a pick of the wrong shape or kind, a
    list outside its ``min`` and ``max``, a pick without ``channel`` and ``kind``, settings
    that do not fit. The error's ``field`` attribute is the field of the form it is about;
    ``collect_form`` gives every fault instead.
    """
    form, problems = collect_form(decl, values, roles)
    if problems:
        raise _refuse(problems[0]["message"], problems[0]["field"] or None)
    return form


def _picks(decl, role, given, add):
    name = role.name
    if role.shape == "list":
        if given is None:
            given = []
        if not isinstance(given, list):
            add(
                name,
                f"'{name}' takes a list of instruments; got {type(given).__name__}",
            )
            return []
        count = len(given)
        if count < role.min:
            add(name, f"'{name}': {count} picked; it needs at least {role.min}")
        if role.max is not None and count > role.max:
            add(name, f"'{name}': {count} picked; it takes at most {role.max}")
        found = [
            _pick(decl, role, index, item, add) for index, item in enumerate(given)
        ]
        return [pick for pick in found if pick is not None]
    if given is None:
        if role.shape != "optional":
            add(
                name,
                f"instrument '{name}' ({decl.kinds[role.name].__name__}) is not picked; "
                "pick a channel for it",
            )
        return None
    if isinstance(given, list):
        add(name, f"'{name}' takes one instrument, not a list")
        return None
    return _pick(decl, role, None, given, add)


def _pick(decl, role, index, item, add) -> Pick | None:
    label = role.name if index is None else f"{role.name}[{index}]"
    if (
        not isinstance(item, dict)
        or not isinstance(item.get("channel"), str)
        or not isinstance(item.get("kind"), str)
    ):
        add(
            label,
            f"'{label}' must be "
            + '{"channel": text, "kind": text}'
            + f"; got {item!r}",
        )
        return None
    if item["kind"] != decl.kinds[role.name].__name__:
        add(
            label,
            f"'{label}': picked as {item['kind']}, but the instrument is "
            f"a {decl.kinds[role.name].__name__}",
        )
        return None
    at_end = item.get("at_end")
    allowed = decl.at_end_of(role)
    if at_end is None:
        at_end = allowed[0] if allowed else "zero"
    elif at_end not in allowed:
        add(
            label,
            f"'{label}': it cannot end as {at_end!r}; its at_end values are: "
            f"{', '.join(allowed) or 'none'}",
        )
        return None
    settings, found = _settings(decl, role, item.get("settings"), label)
    for field, message in found:
        add(field, message)
    if found:
        return None
    fields = tuple(s.name for s in role.settings)
    return Pick(
        role.name,
        index,
        item["channel"],
        item["kind"],
        settings,
        fields,
        at_end,
        item.get("limits"),
        item.get("model"),
        item.get("switches"),
        item.get("label"),
    )


# -- what the author's functions return ---------------------------------------------------------


def _where(func) -> tuple:
    code = getattr(func, "__code__", None)
    if code is None:
        return "", 0
    return code.co_filename, code.co_firstlineno


def _misuse(func, type_name: str, message: str) -> PluginError:
    """The author's function returned something unusable: point at the function."""
    from nanoapp_sdk.runtime.engine import RunError

    file, line = _where(func)
    return PluginError(RunError(type_name, message, file, line, message))


def _call(func, form):
    """``func(form)``; any exception of the author's code becomes a ``PluginError``."""
    from nanoapp_sdk.runtime.engine import _run_error

    try:
        return func(form)
    except Exception as exc:
        raise PluginError(_run_error(exc)) from exc


def _message(func, what: str, field: str, message):
    try:
        return check_text(message, f"{what}: the message for '{field}'", '"Too high"')
    except DeclarationError as error:
        raise _misuse(func, "TypeError", str(error)) from None


def run_check(decl, form: Form) -> list:
    """The problems ``decl.check(form)`` finds: ``[{"field", "message"}]``, in order."""
    return checked(decl, form)[0]


def checked(decl, form: Form) -> tuple[list, dict]:
    """``(problems, notes)`` of ``decl.check(form)``.

    ``check`` may return None, a dict ``{field: message}`` or a list of ``(field, message)``
    pairs, alone or as ``Noted(that, notes)``. A field must be a key ``Form.field`` or
    ``Pick.field`` gives; a message is text or a dict with an ``"en"`` text.
    """
    if decl.check is None:
        return [], {}
    returned = _call(decl.check, form)
    notes: dict = {}
    if isinstance(returned, Noted):
        notes = _notes(decl.check, form, returned.notes)
        returned = returned.result
    if returned is None:
        return [], notes
    if isinstance(returned, dict):
        pairs = list(returned.items())
    elif isinstance(returned, (list, tuple)) and all(
        isinstance(p, (list, tuple)) and len(p) == 2 for p in returned
    ):
        pairs = [tuple(p) for p in returned]
    else:
        raise _misuse(
            decl.check,
            "TypeError",
            "check must return None, a dict {field: message} or a list of "
            f"(field, message) pairs; got {returned!r}",
        )
    problems = []
    for field, message in pairs:
        if not isinstance(field, str) or field not in form._keys:
            raise _misuse(
                decl.check, "ValueError", f"check returned an unknown field {field!r}"
            )
        if field in form._hidden:
            continue  # a hidden field is neither checked nor recorded (R14)
        problems.append(
            {"field": field, "message": _message(decl.check, "check", field, message)}
        )
    return problems, notes


def _notes(func, form: Form, given) -> dict:
    """``{field: text}`` of the notes a hook gave: each on a field of the form, each a text."""
    if not isinstance(given, dict):
        raise _misuse(
            func, "TypeError", f"notes must be {{field: text}}; got {given!r}"
        )
    notes = {}
    for field, text in given.items():
        if not isinstance(field, str) or field not in form._keys:
            raise _misuse(func, "ValueError", f"notes names an unknown field {field!r}")
        try:
            notes[field] = check_text(text, f"the note for '{field}'", '"200 values"')
        except DeclarationError as error:
            raise _misuse(func, "TypeError", str(error)) from None
    return notes


def run_layout(decl, form: Form) -> Layout | None:
    """The checked ``Layout`` ``decl.layout(form)`` returns; None when ``decl`` has none."""
    if decl.layout is None:
        return None
    returned = _call(decl.layout, form)
    if not isinstance(returned, Layout):
        raise _misuse(
            decl.layout, "TypeError", "layout must return Layout(columns, plots)"
        )
    try:
        return returned.check()
    except LayoutError as error:
        raise _misuse(decl.layout, "LayoutError", str(error)) from None


def run_confirm(decl, form: Form) -> list:
    """The lines ``decl.confirm(form)`` returns (text, or a dict with ``"en"``)."""
    if decl.confirm is None:
        return []
    returned = _call(decl.confirm, form)
    if returned is None:
        return []
    if not isinstance(returned, (list, tuple)):
        raise _misuse(
            decl.confirm,
            "TypeError",
            f"confirm must return a list of lines (text); got {returned!r}",
        )
    lines = []
    for number, line in enumerate(returned, 1):
        try:
            lines.append(
                check_text(line, f"confirm: line {number}", '"Sweep 0 to 1 V"')
            )
        except DeclarationError as error:
            raise _misuse(decl.confirm, "TypeError", str(error)) from None
    return lines


def file_hook(decl, file: str):
    """The ``from_file`` function of the heading whose file field is ``file``, or None."""
    return next((f for n, f in decl.from_files.values() if n == file), None)


def run_file_fields(decl, form: Form, new: bool, file: str) -> dict:
    """``{"fields": {name: {"choices", "value", "shown"}}, "notes": {field: text}}`` from the hook of ``file``'s heading.
    A hook that raises is a problem on its file field; any other mistake is a
    ``PluginError``. ``value`` is sent only when ``new``."""
    func = file_hook(decl, file)
    try:
        if func is None:
            raise ValueError("no from_file heading on this field")
        returned = func(form, new)
        notes = {}
        if isinstance(returned, Noted):
            notes, returned = returned.notes, returned.result
    except Exception as exc:
        problem = {"field": file, "message": str(exc) or type(exc).__name__}
        return {"fields": {}, "problems": [problem]}
    if not isinstance(returned, dict):
        raise _misuse(
            func,
            "TypeError",
            f"from_file returns {{field: FromFile(...)}}; got {returned!r}",
        )
    members = {p.name for p in decl.spec.parameters if p.from_file == file} - {file}
    fields: dict = {}
    for name, one in returned.items():
        if name not in members:
            raise _misuse(
                func,
                "ValueError",
                f"from_file returned '{name}': not a field under {file}'s heading",
            )
        if not (
            isinstance(one, FromFile)
            and isinstance(one.shown, bool)
            and (one.choices is None or isinstance(one.choices, (list, tuple)))
        ):
            raise _misuse(
                func, "TypeError", f"'{name}': give FromFile(choices, value, shown)"
            )
        if one.choices is not None and one.value not in (None, *one.choices):
            raise _misuse(
                func,
                "ValueError",
                f"'{name}': value {one.value!r} is not among its choices",
            )
        fields[name] = {
            "choices": None if one.choices is None else list(one.choices),
            "value": one.value if new else None,
            "shown": one.shown,
        }
    return {"fields": fields, "notes": _notes(func, form, notes)}


# the most levels of a role a worker sends for a preview; the core keeps the full count
PLAN_POINTS = 20_000


def _picked(entry) -> list:
    """The picks of one role's form value: none, one, or a list."""
    return [
        one
        for one in (entry if isinstance(entry, list) else [entry])
        if one is not None
    ]


def _levels_of(decl, given) -> list:
    """The checked ``levels`` of a role's plan: floats, or a ``TypeError`` that says why not."""
    levels = []
    for number, level in enumerate(given, 1):
        if (
            isinstance(level, bool)
            or not isinstance(level, (int, float))
            or not math.isfinite(level)
        ):
            raise _misuse(
                decl.plan,
                "TypeError",
                f"plan: level {number} must be a finite number; got {level!r}",
            )
        levels.append(float(level))
    return levels


def run_plan(decl, form: Form) -> dict:
    """What ``decl.plan(form)`` says the run sets: ``{"levels": {key: [float, ...]}, "seconds", "points", "rows"}``.

    ``plan`` returns either ``{key: [level, ...]}`` (the levels the run sets, in order) or
    ``{"levels": {key: [...]}, "seconds": 90.0}``, which adds the time the run is expected to take
    and ``"points": 861``, the number of points it measures (the longest list when not given);
    ``"rows": 200``, the points of one repeat (the page's "row 41 of 200"; a run of repeats
    says it, else None); ``seconds``, ``points`` and ``rows`` are None for the first shape. The second shape is the one whose
    ``"levels"`` is itself a dict (a parameter may be called ``levels``). A key is a pick
    (``"sine"``, or ``"aux[1]"`` in a list of instruments) or a parameter's name; any other is
    refused, a whole list of instruments too. No ``plan`` (or None returned) has no levels.
    """
    empty = {"levels": {}, "seconds": None, "points": None, "rows": None}
    if decl.plan is None:
        return empty
    returned = _call(decl.plan, form)
    if returned is None:
        return empty

    def refuse(message):
        return _misuse(decl.plan, "TypeError", f"plan must return {message}")

    if not isinstance(returned, dict):
        raise refuse(
            f'a dict {{role: [levels]}} or {{"levels": ..., "seconds": ...}}; got {returned!r}'
        )
    seconds = points = rows = None
    if isinstance(returned.get("levels"), dict):
        extra = sorted(set(returned) - {"levels", "seconds", "points", "rows"}, key=str)
        if extra:
            raise refuse(
                f"only 'levels', 'seconds', 'points' and 'rows'; got '{extra[0]}' as well"
            )
        seconds = returned.get("seconds")
        if seconds is not None and (
            isinstance(seconds, bool)
            or not isinstance(seconds, (int, float))
            or not math.isfinite(seconds)
            or seconds < 0
        ):
            raise refuse(
                f"'seconds' as a number of seconds, 0 or more; got {seconds!r}"
            )
        seconds = None if seconds is None else float(seconds)
        points = returned.get("points")
        if points is not None and (
            isinstance(points, bool) or not isinstance(points, int) or points < 0
        ):
            raise refuse(f"'points' as a whole number, 0 or more; got {points!r}")
        rows = returned.get("rows")
        if rows is not None and (
            isinstance(rows, bool) or not isinstance(rows, int) or rows < 0
        ):
            raise refuse(f"'rows' as a whole number, 0 or more; got {rows!r}")
        returned = returned["levels"]
    names = [p.name for p in decl.spec.parameters]
    picks = [
        one.field()
        for role in decl.spec.roles
        for one in _picked(form._values[role.name])
    ]
    levels = {}
    for key, given in returned.items():
        if not isinstance(key, str):
            raise refuse(f"keys that are picks or parameters; got {key!r}")
        if key not in picks and key not in names:
            raise refuse(
                f"keys that are picks ({', '.join(picks) or 'none'}) or parameters "
                f"({', '.join(names) or 'none'}); got '{key}'"
            )
        if not isinstance(given, (list, tuple)):
            raise refuse(f"a list of numbers for '{key}'; got {given!r}")
        levels[key] = _levels_of(decl, given)
    return {"levels": levels, "seconds": seconds, "points": points, "rows": rows}


def thin_levels(levels: dict, limit: int = PLAN_POINTS) -> tuple:
    """``(thinned, counts)``: each role's levels spread evenly down to ``limit`` points, ends
    kept, and the full length of each (what the page counts points from)."""
    thinned, counts = {}, {}
    for role, found in levels.items():
        counts[role] = len(found)
        if len(found) <= limit:
            thinned[role] = list(found)
        elif limit <= 1:
            thinned[role] = list(found[:limit])
        else:
            last = len(found) - 1
            thinned[role] = [found[n * last // (limit - 1)] for n in range(limit)]
    return thinned, counts


def layout_parts(layout: Layout) -> tuple:
    """``(units, labels, plots, log_columns)`` of a checked layout, as ``@experiment`` stores them."""

    def refuse(message):
        raise LayoutError(message)

    units, labels = _check_columns(layout.columns, refuse)
    plots = _check_plots(layout.plots, units, refuse)
    return units, labels, plots, log_columns_of(plots)
