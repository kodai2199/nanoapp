"""The form an experiment's ``check``, ``layout`` and ``confirm`` see. Private.

``build_form`` turns parameter values and the picked channels (plain data, as they come
over the wire) into a ``Form``; ``run_check``, ``run_layout`` and ``run_confirm`` call the
author's functions on it and check what they return. A mistake in what the author wrote
comes out as ``PluginError`` (carrying a ``RunError`` that points at the author's file and
line); a value that does not fit the declaration is a ``ParameterError`` naming it.

Picked channels, ``roles`` of ``build_form``: ``{role: None | pick | [pick, ...]}`` where a
pick is ``{"channel": text, "kind": text, "settings": {...}}``.

Example:

    >>> from nanoapp_sdk import Param, Roles, experiment, kinds
    >>> from nanoapp_sdk._form import build_form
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

from ._text import check_text
from .errors import DeclarationError, ParameterError
from .experiment import Layout, LayoutError, Plot, _check_columns, _check_plots
from .params import _matches, check_value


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
    and ``at_end`` ("zero" or "hold": how the run leaves the channel; the pick's own, else
    its role's first ending).
    """

    def __init__(self, role, index, channel, kind, settings, fields=(), at_end="zero"):
        self.role = role
        self.index = index
        self.channel = channel
        self.kind = kind
        self.settings = settings
        self.at_end = at_end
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


def settings_class(spec, name: str):
    """The ``Settings`` subclass the role ``name`` carries (its ``each``), or None."""
    try:
        default = inspect.signature(spec.func).parameters[name].default
    except (KeyError, TypeError, ValueError):
        return None
    return getattr(default, "each", None)


def _refuse(message: str, field: str | None):
    """A ``ParameterError`` that says which field of the form it is about (``.field``)."""
    error = ParameterError(message)
    error.field = field
    return error


def _check_each(specs, given: dict) -> tuple:
    """Check every one of ``specs`` on its own: ``(values, [(name, message)])``.

    ``check_values`` stops at the first fault without saying which value it was; a form
    needs the field at fault, and all of them. An unknown name is a problem on itself; a
    parameter whose ``when`` does not hold is left out and what was given for it ignored,
    as ``check_values`` does; a file parameter with no value is a problem on itself. A bad
    value is a problem on its parameter, which then counts as its default (None for a file).
    """
    by_name = {spec["name"]: spec for spec in specs}
    problems = [
        (key, f"unknown parameter '{key}'; parameters are: {', '.join(by_name)}")
        for key in given
        if key not in by_name
    ]
    found: dict = {}  # name -> (shown, value)

    def resolve(spec):
        name = spec["name"]
        if name in found:
            return found[name]
        found[name] = (False, None)  # a loop shows nothing; declarations refuse loops
        when = spec.get("when")
        if when is not None:
            other = by_name.get(when["name"])
            shown, value = resolve(other) if other is not None else (False, None)
            if not shown or not _matches(value, when["values"]):
                return found[name]
        if name in given:
            try:
                value = check_value(spec, given[name])
            except ParameterError as error:
                problems.append((name, str(error)))
                value = spec.get("default")
        elif spec["type"] == "file":
            problems.append((name, f"parameter '{name}' needs a file"))
            value = None
        else:
            value = spec["default"]
        found[name] = (True, value)
        return found[name]

    values = {}
    for spec in specs:
        shown, value = resolve(spec)
        if shown:
            values[spec["name"]] = value
    return values, problems


def _settings(spec, role, given, label: str) -> tuple:
    """``(settings, [(field, message)])`` for one pick: the object, or every fault."""
    each = settings_class(spec, role.name) if role.settings else None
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
    names = [s["name"] for s in role.settings]
    _values, found = _check_each(role.settings, given)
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


def role_settings(spec, role, given, label: str):
    """The checked ``Settings`` object of one pick, or None for a role without settings.

    ``given`` is the plain dict of the pick (or None); ``label`` names the pick in messages.
    A refusal carries ``.field``: ``label``, or ``label.setting`` for a setting at fault.
    """
    settings, problems = _settings(spec, role, given, label)
    if problems:
        field, message = problems[0]
        raise _refuse(message, field)
    return settings


def collect_form(spec, values, roles) -> tuple:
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
    checked, found = _check_each(spec.parameters, given)
    for name, message in found:
        add(name, message)
    names = [role.name for role in spec.roles]
    for key in chosen:
        if key not in names:
            add(
                key,
                f"'{key}' is not an instrument of this experiment; "
                f"its instruments are: {', '.join(names) or 'none'}",
            )
    picks = {
        role.name: _picks(spec, role, chosen.get(role.name), add) for role in spec.roles
    }
    if found:
        return None, problems
    parameters = {p["name"]: checked.get(p["name"]) for p in spec.parameters}
    hidden = [p["name"] for p in spec.parameters if p["name"] not in checked]
    return Form(parameters, picks, hidden), problems


def build_form(spec, values: dict | None, roles: dict | None) -> Form:
    """The ``Form`` of ``spec`` for these parameter values and picked channels.

    ``values`` are checked like a run's (``check_values``: defaults fill in, a hidden
    parameter is left out). Refused with a ``ParameterError`` naming the first fault: a role
    that does not exist, a required one not picked, a pick of the wrong shape or kind, a
    list outside its ``min`` and ``max``, a pick without ``channel`` and ``kind``, settings
    that do not fit. The error's ``field`` attribute is the field of the form it is about;
    ``collect_form`` gives every fault instead.
    """
    form, problems = collect_form(spec, values, roles)
    if problems:
        raise _refuse(problems[0]["message"], problems[0]["field"] or None)
    return form


def _picks(spec, role, given, add):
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
            _pick(spec, role, index, item, add) for index, item in enumerate(given)
        ]
        return [pick for pick in found if pick is not None]
    if given is None:
        if role.shape != "optional":
            add(
                name,
                f"instrument '{name}' ({role.kind.__name__}) is not picked; "
                "pick a channel for it",
            )
        return None
    if isinstance(given, list):
        add(name, f"'{name}' takes one instrument, not a list")
        return None
    return _pick(spec, role, None, given, add)


def _pick(spec, role, index, item, add) -> Pick | None:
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
    if item["kind"] != role.kind.__name__:
        add(
            label,
            f"'{label}': picked as {item['kind']}, but the instrument is "
            f"a {role.kind.__name__}",
        )
        return None
    ending = item.get("at_end")
    allowed = tuple(role.at_end)
    if ending is None:
        ending = allowed[0] if allowed else "zero"
    elif ending not in allowed:
        add(
            label,
            f"'{label}': it cannot end as {ending!r}; its endings are: "
            f"{', '.join(allowed) or 'none'}",
        )
        return None
    settings, found = _settings(spec, role, item.get("settings"), label)
    for field, message in found:
        add(field, message)
    if found:
        return None
    fields = tuple(s["name"] for s in role.settings)
    return Pick(
        role.name, index, item["channel"], item["kind"], settings, fields, ending
    )


# -- what the author's functions return ---------------------------------------------------------


def _where(func) -> tuple:
    code = getattr(func, "__code__", None)
    if code is None:
        return "", 0
    return code.co_filename, code.co_firstlineno


def _misuse(func, type_name: str, message: str) -> PluginError:
    """The author's function returned something unusable: point at the function."""
    from ._engine import RunError

    file, line = _where(func)
    return PluginError(RunError(type_name, message, file, line, message))


def _call(func, form):
    """``func(form)``; any exception of the author's code becomes a ``PluginError``."""
    from ._engine import _run_error

    try:
        return func(form)
    except Exception as exc:
        raise PluginError(_run_error(exc)) from exc


def _message(func, what: str, field: str, message):
    try:
        return check_text(message, f"{what}: the message for '{field}'", '"Too high"')
    except DeclarationError as error:
        raise _misuse(func, "TypeError", str(error)) from None


def run_check(spec, form: Form) -> list:
    """The problems ``spec.check(form)`` finds: ``[{"field", "message"}]``, in order.

    ``check`` may return None, a dict ``{field: message}`` or a list of ``(field, message)``
    pairs. A field must be a key ``Form.field`` or ``Pick.field`` gives; a message is text or
    a dict with an ``"en"`` text.
    """
    if spec.check is None:
        return []
    returned = _call(spec.check, form)
    if returned is None:
        return []
    if isinstance(returned, dict):
        pairs = list(returned.items())
    elif isinstance(returned, (list, tuple)) and all(
        isinstance(p, (list, tuple)) and len(p) == 2 for p in returned
    ):
        pairs = [tuple(p) for p in returned]
    else:
        raise _misuse(
            spec.check,
            "TypeError",
            "check must return None, a dict {field: message} or a list of "
            f"(field, message) pairs; got {returned!r}",
        )
    problems = []
    for field, message in pairs:
        if not isinstance(field, str) or field not in form._keys:
            raise _misuse(
                spec.check, "ValueError", f"check returned an unknown field {field!r}"
            )
        if field in form._hidden:
            continue  # a hidden field is neither checked nor recorded (R14)
        problems.append(
            {"field": field, "message": _message(spec.check, "check", field, message)}
        )
    return problems


def run_layout(spec, form: Form) -> Layout | None:
    """The checked ``Layout`` ``spec.layout(form)`` returns; None when ``spec`` has none."""
    if spec.layout is None:
        return None
    returned = _call(spec.layout, form)
    if not isinstance(returned, Layout):
        raise _misuse(
            spec.layout, "TypeError", "layout must return Layout(columns, plots)"
        )
    try:
        return returned.check()
    except LayoutError as error:
        raise _misuse(spec.layout, "LayoutError", str(error)) from None


def run_confirm(spec, form: Form) -> list:
    """The lines ``spec.confirm(form)`` returns (text, or a dict with ``"en"``)."""
    if spec.confirm is None:
        return []
    returned = _call(spec.confirm, form)
    if returned is None:
        return []
    if not isinstance(returned, (list, tuple)):
        raise _misuse(
            spec.confirm,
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
            raise _misuse(spec.confirm, "TypeError", str(error)) from None
    return lines


def layout_parts(layout: Layout) -> tuple:
    """``(units, labels, plots, log_columns)`` of a checked layout, as ``@experiment`` stores them."""

    def refuse(message):
        raise LayoutError(message)

    units, labels = _check_columns(layout.columns, refuse)
    plots = _check_plots(layout.plots, units, refuse)
    return units, labels, plots, log_columns_of(plots)


def log_columns_of(plots) -> frozenset:
    """The names of the columns a plot draws on a log axis."""
    return frozenset(
        column
        for plot in plots
        if isinstance(plot, Plot)
        for column, log in ((plot.x, plot.log_x), (plot.y, plot.log_y))
        if log and isinstance(column, str)
    )
