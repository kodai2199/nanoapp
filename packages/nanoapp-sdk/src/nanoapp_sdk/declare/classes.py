"""``Experiment`` and ``Analysis``: an experiment or an analysis written as a class.

Both forms make the same declaration. Private: ``read``, called by the decorators, turns
a class into what the function form reads from a signature.
"""

from __future__ import annotations

import copy
import inspect
import keyword
import os
import re
import sys
import typing
from types import MappingProxyType, SimpleNamespace
from typing import NamedTuple

from nanoapp_sdk._text import plain
from nanoapp_sdk.declare._signature import refuser, takes_form
from nanoapp_sdk.declare.analysis import Inputs
from nanoapp_sdk.declare.experiment import Role, Roles, _Options
from nanoapp_sdk.declare.params import Heading, Line, Param, Params, _Block
from nanoapp_sdk.spec import ParamSpec

__all__ = ["Analysis", "Experiment"]

_RESERVED = {"analyse", "check", "confirm", "field", "layout", "measure", "plan"}


class _Declared:
    """What both bases share: read-only values, and ``field`` for the form's hooks."""

    def __setattr__(self, name, value):
        _guard(self, name, "set")
        super().__setattr__(name, value)

    def __delattr__(self, name):
        _guard(self, name, "delete")
        super().__delattr__(name)

    def field(self, name: str) -> str:
        """In ``check``, ``layout``, ``plan`` and ``confirm``: the key of a parameter or instrument."""
        form = self.__dict__.get("_form")
        if form is None:
            raise RuntimeError("field() is for check, layout, plan and confirm")
        return form.field(name)


def _guard(obj, name, what):
    if name in getattr(type(obj), "_nanoapp_names", ()):
        raise AttributeError(f"values are read-only: cannot {what} '{name}'")


@typing.dataclass_transform(kw_only_default=True, field_specifiers=(Param, Role, Roles))
class Experiment(_Declared):
    """An experiment as a class: write ``measure(self, run)``, decorate with ``@experiment``.

    ``vds: float = Param(0.1)`` is a parameter, ``gate: kinds.SourceMeter = Role()`` an
    instrument; ``Heading("Name", [a, b])``, ``Params({...})`` and ``Reference.under(heading)``
    (a ``Settings`` class) group, repeat and reuse them. In ``measure`` the instruments are
    live; in ``check``, ``layout``, ``plan`` and ``confirm`` (each ``(self)``) ``self`` is
    the form. Values cannot be set.

    Example:

        >>> from nanoapp_sdk import Experiment, Param, experiment, testing
        >>> @experiment(name="Offset", columns={"x": "V"})
        ... class Offset(Experiment):
        ...     level: float = Param(0.5, unit="V")
        ...     def measure(self, run):
        ...         run.emit(x=self.level)
        >>> testing.start(Offset, params={"level": 0.25}).wait().points
        [{'x': 0.25}]
    """


@typing.dataclass_transform(kw_only_default=True, field_specifiers=(Param,))
class Analysis(_Declared):
    """An analysis as a class: write ``analyse(self, run, source=Input(vg="V"))``.

    Like ``Experiment`` without instruments; what it reads stays the argument declared by
    its default, ``Inputs(...)`` (a list of runs) or ``Input(...)`` (one run).

    Example:

        >>> from nanoapp_sdk import Analysis, Input, analysis, testing
        >>> @analysis(name="Peak", columns={"peak": "A"})
        ... class Peak(Analysis):
        ...     def analyse(self, run, source=Input(ids="A")):
        ...         run.emit(peak=max(source["ids"]))
        >>> testing.start(Peak, runs=[{"columns": {"ids": [1.0, 3.0]}}]).wait().points
        [{'peak': 3.0}]
    """


class _Values:
    """The read-only values of one block: ``self.reference.frequency``."""

    def __init__(self, values):
        object.__setattr__(self, "_v", MappingProxyType(values))

    def __getattr__(self, name):
        try:
            return self._v[name]
        except KeyError:
            raise AttributeError(name) from None

    def __setattr__(self, name, value):
        raise AttributeError(f"values are read-only: cannot set '{name}'")

    __delattr__ = __setattr__


def _instance(cls, info, values, form=None):
    """``cls`` with its values set; ``values`` maps parameter and instrument names."""
    obj = object.__new__(cls)
    state = obj.__dict__
    state.update((name, values[name]) for name in info.names)
    for attr, (prefix, names) in info.blocks.items():
        state[attr] = _Values({n: values[prefix + n] for n in names})
    for attr, names in info.loops.items():
        state[attr] = MappingProxyType({n: values[n] for n in names})
    if form is not None:
        state["_form"] = form
    return obj


class _Hook:
    """``check``, ``layout``, ``plan`` or ``confirm``: called with the form, runs the method."""

    def __init__(self, cls, info, name):
        self._cls, self._info, self._method = cls, info, getattr(cls, name)
        self.__name__, self.__code__ = name, self._method.__code__

    def __call__(self, form):
        return self._method(_instance(self._cls, self._info, form._values, form))


class Read(NamedTuple):
    """What a class gives the decorator: ``items`` are a function's arguments after ``run``
    (``(name, annotation, default)``, or a ready ``ParamSpec``); ``func(run, **values)`` runs the body."""

    where: str
    items: list
    hooks: dict
    func: object
    drawings: list  # (heading, function(form)): each ``Heading(drawing=)``, ``@drawn``


def read(cls, kind: str, given: dict) -> Read:
    """Read ``cls`` (``kind``: ``"experiment"`` or ``"analysis"``), or ``DeclarationError``.

    ``given`` holds the hooks the decorator was given: none may be, in a class."""
    base, body = (
        (Experiment, "measure") if kind == "experiment" else (Analysis, "analyse")
    )
    refuse = refuser(_where(cls))
    if not issubclass(cls, base):
        refuse(f"write 'class {cls.__name__}({base.__name__}):'")
    for hook in (h for h, fn in given.items() if fn is not None):
        refuse(f"{hook} is a method of the class: write 'def {hook}(self): ...' in it")
    try:
        hints = typing.get_type_hints(cls, include_extras=True)
    except Exception as error:
        refuse(
            f"the annotations cannot be read ({error}); import their names at module level"
        )
    attrs = {}  # a base class's first; an override keeps its place
    for klass in reversed(cls.__mro__):
        if issubclass(klass, base) and klass not in (base, _Declared):
            attrs.update({n: (klass, v) for n, v in vars(klass).items()})
    info = SimpleNamespace(names=[], blocks={}, loops={})
    entries, headings, owners = [], {}, {}  # entry: [name, annotation, default]

    def claim(name, owner, at, block=False):
        if name.startswith("_") or name in _RESERVED:
            at(f"'{name}' is a name of the class itself; choose another")
        if name in owners:
            first, was_block = owners[name]
            hint = ' (a block takes prefix="b")' if block or was_block else ""
            at(f"'{name}' is made twice, by '{first}' and '{owner}'; rename one{hint}")
        owners[name] = (owner, block)

    for name, (klass, value) in attrs.items():
        at = refuser(_where(klass, name))
        if isinstance(value, (Param, _Options)):
            if isinstance(value, _Options) and kind == "analysis":
                at(f"'{name}': an analysis has no instruments; it reads finished runs")
            if name not in hints:
                at(f"'{name}' has no type: write '{name}: float = Param(...)'")
            claim(name, name, at)
            entries.append([name, hints[name], value, at])
        elif isinstance(value, Params):
            claim(name, name, at)
            info.loops[name] = list(value.mapping)
            for key, param in value.mapping.items():
                if not key.isidentifier() or keyword.iskeyword(key):
                    at(f"'{name}': key {key!r} is not a Python name")
                if type(param.default) not in (bool, int, float, str):
                    at(f"'{name}': entry {key!r} needs a bool, int, float or str")
                claim(key, name, at)
                entries.append([key, type(param.default), param, at])
        elif isinstance(value, _Block):
            claim(name, name, at)
            try:
                specs = value.specs()
            except Exception as error:
                at(f"'{name}': {error}")
            prefix = f"{value.prefix}_" if value.prefix else ""
            info.blocks[name] = (prefix, [s.name.removeprefix(prefix) for s in specs])
            for spec in specs:
                claim(spec.name, name, at, block=True)
                entries.append([spec.name, None, spec, at])
        elif isinstance(value, Heading):
            headings[name] = (value, at)
        elif isinstance(value, Line):
            at(
                f"'{name}': a Line goes in the members of a Heading: Heading('Sweep', [Line(a, b)])"
            )
        elif isinstance(value, Inputs):
            at(f"'{name}': write it as the default of an argument of analyse")
        elif name in hints and typing.get_origin(hints[name]) is not typing.ClassVar:
            at(f"'{name}': write '{name}: float = Param({value!r})'")
    for name, hint in hints.items():
        if (
            name not in attrs
            and name[0] != "_"
            and typing.get_origin(hint) is not typing.ClassVar
        ):
            refuser(_where(cls, name))(
                f"'{name}': an annotation alone is no field: add '= Param(...)' "
                "(a parameter) or '= Role()' (an instrument)"
            )
    _place_headings(entries, headings)
    drawings = [(h, h.drawing) for h, _ in headings.values() if h.drawing is not None]
    for name, (klass, value) in attrs.items():
        mine = getattr(value, "_nanoapp_drawn", None)
        if mine is None:
            continue
        at = refuser(_where(klass, name))
        if not any(mine is h for h, _ in headings.values()):
            at(
                f"@drawn({plain(mine.text)!r}): write the heading in the class body "
                "before the method, 'sweep = Heading(...)'"
            )
        if not takes_form(value):
            at(f"a drawn method takes only self: write 'def {name}(self): ...'")
        drawings.append((mine, _Hook(cls, info, name)))
    items = [e[2] if isinstance(e[2], ParamSpec) else tuple(e[:3]) for e in entries]
    info.names = [e[0] for e in entries if not isinstance(e[2], ParamSpec)]
    method, extra = _body(cls, body, refuse)
    argument = None
    if kind == "analysis":
        if len(extra) != 1 or not isinstance(extra[0].default, Inputs):
            refuse(
                "analyse needs one argument with an Inputs(...) or Input(...) default: "
                "write 'def analyse(self, run, source=Input(vg=\"V\"))'"
            )
        argument = extra[0].name
        items.append((argument, None, extra[0].default))
    elif extra:
        refuse("measure takes only (self, run)")
    hooks = {}
    for hook in ("check", "layout", "confirm", "plan")[: 4 if body == "measure" else 2]:
        found = getattr(cls, hook, None)
        if found is not None and not takes_form(found):
            refuse(f"{hook} takes only self: write 'def {hook}(self): ...'")
        hooks[hook] = None if found is None else _Hook(cls, info, hook)
    cls._nanoapp_names = frozenset(owners) | frozenset(info.names)
    return Read(
        _where(cls), items, hooks, _runner(cls, info, method, argument, items), drawings
    )


def _place_headings(entries, headings):
    """Give each parameter its heading (its own ``heading=``, or the ``Heading`` listing it) and its line."""
    by_id = {id(e[2]): e for e in entries if isinstance(e[2], Param)}
    given = {}  # id of a parameter -> the heading that lists it
    lines = {}  # id of a parameter -> the number of its Line, from 1
    for heading, at in headings.values():
        for item in heading.members or ():
            if isinstance(item, Line):
                number = max(lines.values(), default=0) + 1
            for member in item.members if isinstance(item, Line) else (item,):
                entry = by_id.get(id(member))
                if entry is None:
                    at(
                        f"heading '{plain(heading.text)}' lists {member!r}: not a parameter of this class"
                    )
                clash = member.heading is not None and not _same(
                    member.heading, heading
                )
                if given.setdefault(id(member), heading) != heading or clash:
                    at(f"'{entry[0]}' is under two headings; give it one")
                if isinstance(item, Line):
                    if id(member) in lines:
                        at(f"'{entry[0]}' is in two lines; give it one")
                    lines[id(member)] = number
    for entry in entries:
        param = entry[2]
        if not isinstance(param, Param):
            continue
        shown = given.get(id(param), param.heading)
        if isinstance(shown, Heading) and shown.members:
            shown = Heading(
                shown.text, folded=shown.folded, from_file=shown.from_file
            )  # what the manifest keeps
        number = lines.get(id(param))
        if shown is not param.heading or number:
            entry[2] = param = copy.copy(param)
            param.heading, param.line = shown, number


def _same(one, other) -> bool:
    return (one if isinstance(one, Heading) else Heading(one)) == other


def _body(cls, name, refuse):
    """``(method, arguments after run)`` of the body method ``name``, or ``refuse(message)``."""
    method = getattr(cls, name, None)
    shown = f"{name}(self, run)"
    if not callable(method):
        refuse(f"needs the method 'def {shown}: ...'")
    arguments = list(inspect.signature(method).parameters.values())
    if len(arguments) < 2 or arguments[1].name != "run":
        refuse(f"the argument after self must be called 'run': write 'def {shown}'")
    return method, arguments[2:]


def _runner(cls, info, method, argument, items):
    """``decl.func``: ``func(run, **values)`` makes the instance and runs the body."""

    def func(run, **values):
        reading = {} if argument is None else {argument: values.pop(argument)}
        return method(_instance(cls, info, values), run, **reading)

    roles = [  # the form reads a role's options from the signature
        inspect.Parameter(name, inspect.Parameter.KEYWORD_ONLY, default=default)
        for name, _, default in (i for i in items if isinstance(i, tuple))
        if isinstance(default, _Options)
    ]
    first = inspect.Parameter("run", inspect.Parameter.POSITIONAL_OR_KEYWORD)
    func.__signature__ = inspect.Signature([first, *roles])
    return func


def _where(klass, name=None) -> str:
    """``file.py:line:`` of the class statement, or of ``name`` written in its body."""
    module = sys.modules.get(klass.__module__)
    file = os.path.basename(getattr(module, "__file__", None) or f"<{klass.__name__}>")
    try:
        lines, start = inspect.getsourcelines(klass)
    except (OSError, TypeError):
        return f"{file}:"
    line = next((n for n, t in enumerate(lines) if t.lstrip().startswith("class ")), 0)
    if name is not None:
        pattern = re.compile(rf"\s*{re.escape(name)}\s*[:=]")
        line = next((n for n, t in enumerate(lines) if pattern.match(t)), line)
    return f"{file}:{start + line}:"
