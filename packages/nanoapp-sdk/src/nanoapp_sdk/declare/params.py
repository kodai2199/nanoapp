"""Parameters: what the operator may set, and the rules that accept or refuse a value.

``Param`` is what the author writes; ``describe`` makes the ``ParamSpec`` (in
``nanoapp_sdk.spec``) the manifest and the rules work on, so the app can check a value
without loading the plugin. The rules exist once, in ``nanoapp_sdk.spec``.

A parameter as the manifest holds it (``ParamSpec.to_data``)::

    {"name": "vds", "type": "float", "unit": "V", "default": 0.1, "min": -1.0, "max": 1.0}

Keys, in this order: ``name``, ``type`` (``"float"``, ``"int"``, ``"bool"`` or ``"str"``),
``unit``, ``default``, ``min``, ``max``, ``slider``, ``step``, ``choices``, ``choice_labels``, ``label``, ``help``, ``heading``,
``folded``, ``when``. Only ``name``, ``type`` and ``default`` are always there; the others appear only
when the author gave them. For a ``float`` parameter, ``default``, ``min``, ``max`` and
``choices`` are stored as floats. ``slider`` (``"linear"`` or ``"log"``, from ``slider=True`` or
``"log"``) and ``step`` are for a float or int with both bounds (and ``step`` above 0, whole
for an int): the form draws a slider and arrows. ``"type": "list[str]"`` (or ``list[int]``,
``list[float]``) is a multi-select: ``choices`` required, ``default`` the options ticked first,
``min`` and ``max`` how many may be ticked, and the value a list in ``choices`` order.

``heading`` is a heading (text, or one text per language) under which the form collects
fields; a ``Heading(text, folded=True)`` also says the heading starts folded, which adds
``"folded": true`` right after ``heading`` (the key is absent for any other heading, which
starts open). ``when`` is ``{"name": other, "values": [...]}``: the field shows, and is checked
and recorded, only when the field called ``other`` has one of those values.

A file parameter (annotation ``File``) has no default::

    {"name": "voltages", "type": "file", "suffixes": [".csv"], "max_kb": 512}

Keys, in this order: ``name``, ``type``, ``suffixes``, ``max_kb``, ``label``, ``help``,
``heading`` (and ``folded``), ``when``. Its value is a ``File``.
"""

from __future__ import annotations

import inspect
import math
import types
import typing
from collections.abc import Mapping
from dataclasses import dataclass, field, replace

from nanoapp_sdk._text import check_text, plain, readable
from nanoapp_sdk.errors import DeclarationError
from nanoapp_sdk.spec import ParamSpec, When
from nanoapp_sdk.file import File
from nanoapp_sdk.values import (
    DEFAULT_MAX_KB,
    LIST_OF,
    MAX_KB,
    describe_type,
    fill_values,
    kind_of,
)

__all__ = ["File", "FromFile", "Heading", "Line", "Param", "Params", "Settings"]

_MISSING = object()  # Param(...) written without a default


class Heading:
    """A heading of the form that says whether its fields start folded.

    ``Heading(text, members=None, folded=False, drawing=None)``; ``text`` is the heading (text,
    or one text per language, as ``Param(heading=...)`` takes it). Give it as ``heading=`` of a
    ``Param`` or of a role's settings. A heading written as plain text starts open; a ``Heading``
    with ``folded=True`` starts folded, and the operator can open it. Every field of
    one experiment that names the same heading must agree on ``folded``.

    ``drawing=fn`` (``fn(form)`` returns a list of ``Path``) puts a small drawing beside the
    heading's fields; naming the same heading elsewhere, as text, shares it.
    ``from_file=("file", fn)``: ``fn(form, new)`` returns ``{field: FromFile(...)}``.

    In a class, ``members`` lists its own parameters, ``Heading("Filter", [slope, tau])``,
    as ``heading=`` on each would; a parameter has one heading. Functions have no use for it.

    Example:

        >>> from nanoapp_sdk import Heading, Param
        >>> spec = Param(1.0, heading=Heading("Advanced", folded=True)).describe("x", float)
        >>> spec.heading, spec.folded
        ('Advanced', True)
    """

    __slots__ = ("text", "members", "folded", "drawing", "from_file")

    def __init__(
        self, text, members=None, folded: bool = False, drawing=None, from_file=None
    ):
        self.text = text
        self.members = members
        self.folded = folded
        self.drawing = drawing
        self.from_file = from_file

    def __eq__(self, other):
        if not isinstance(other, Heading):
            return NotImplemented
        return (self.text, self.folded) == (other.text, other.folded)

    def __hash__(self):
        return hash(repr((self.text, self.folded)))

    def __repr__(self):
        return f"Heading({self.text!r}, folded={self.folded!r})"


@dataclass(frozen=True)
class FromFile:
    """What a ``from_file`` hook says of one field: its ``choices`` (None: unchanged), the
    ``value`` the file suggests (applied when the file is new) and whether it is ``shown``.

    >>> from nanoapp_sdk import FromFile
    >>> FromFile(choices=["a", "b"], value="b").shown
    True
    """

    choices: list | tuple | None = None
    value: object = None
    shown: bool = True


@dataclass(frozen=True)
class Noted:
    """What a ``check`` or ``from_file`` hook returns when it also has ``notes``: its usual
    answer as ``result``, and ``notes`` ``{field name: text}`` (text, or ``{"en": ..., "it": ...}``),
    a small line the form shows under any of its fields (the file field too).

    >>> from nanoapp_sdk import Noted
    >>> Noted(None, {"file": "200 values"}).notes
    {'file': '200 values'}
    """

    result: object = None
    notes: Mapping = field(default_factory=dict)


def with_from_file(items, parameters, refuse):
    """``(parameters with ``from_file`` set, {heading text: (file field, function)})``."""
    found: dict = {}
    for item in (i for i in items if isinstance(i, tuple)):
        heading = getattr(item[2], "heading", None)
        hook = getattr(heading, "from_file", None)
        if hook is None:
            continue
        name = plain(heading.text)
        try:
            inspect.signature(hook[1]).bind(None, None)
            ok = isinstance(hook[0], str) and len(hook) == 2
        except (TypeError, ValueError, IndexError, KeyError):
            ok = False
        if not ok:
            refuse(
                f"heading '{name}': from_file is (\"file field\", function(form, new)); "
                f"got {hook!r}"
            )
        if found.setdefault(name, hook) != hook:
            refuse(f"heading '{name}' has two from_file; give it one")
    named = {p.name: p for p in parameters}
    for name, (file, _) in found.items():
        one = named.get(file)
        if one is None or one.type != "file" or plain(one.heading or "") != name:
            refuse(f"heading '{name}': from_file '{file}' is not a File under it")
    return [
        replace(p, from_file=found[plain(p.heading)][0])
        if p.heading is not None and plain(p.heading) in found
        else p
        for p in parameters
    ], found


class Line:
    """Fields that stay on one line of the form: ``Line(a, b)``, written in a ``Heading``'s members.

    The form puts the fields of a ``Line`` side by side when they fit, and never breaks the
    line between them. A ``Line`` is for a class's ``Heading("Sweep", [Line(start, stop), step])``
    only; anywhere else, and a field in two lines, is a ``DeclarationError``. The manifest keeps
    each field's ``line``: the line's number in the experiment, from 1.

    Example:

        >>> from nanoapp_sdk import Experiment, Heading, Line, Param, experiment
        >>> @experiment(name="Sweep", columns={"x": ""})
        ... class Sweep(Experiment):
        ...     start: float = Param(0.0)
        ...     stop: float = Param(1.0)
        ...     sweep = Heading("Sweep", [Line(start, stop)])
        ...     def measure(self, run): pass
        >>> [(p.name, p.line) for p in Sweep.__nanoapp__.spec.parameters]
        [('start', 1), ('stop', 1)]
    """

    __slots__ = ("members",)

    def __init__(self, *members):
        self.members = members

    def __repr__(self):
        return f"Line({', '.join(map(repr, self.members))})"


TYPES = {"float": float, "int": int, "bool": bool, "str": str, "file": File}


class Param:
    """One field of an experiment's form, written as the default of an argument.

    ``Param(default, unit=, min=, max=, slider=, step=, choices=, choice_labels=, label=, help=, heading=, when=, remember=)``. The
    type comes from the argument's annotation (``float``, ``int``, ``bool``, ``str`` or
    ``File``).

    ``label`` names the field, a text or one text per language; without one the argument's name
    is made readable (``vg_start`` shows as "Vg start").

    ``heading`` is a heading the form puts the field under: text, one text per language,
    or a ``Heading`` (which can say the heading starts folded). ``when=(other, value)`` (or
    ``(other, [values])``) shows the field only when the field called ``other`` has
    that value; a hidden field is neither checked nor recorded.

    ``remember="sample"`` (an analysis field) asks the app to keep the value per sample
    and fill it in next time; it appears in the plain data as ``"remember": "sample"``.
    ``Param(None)`` with the annotation ``float | None`` (or ``int | None``, ``str |
    None``) is an optional field: it has no default, takes ``None``, and the plain data
    says ``"optional": true`` right after ``type``.

    A ``File`` parameter has no default: ``Param(suffixes=(".csv",), max_kb=512)``. The
    suffixes are lower-case and start with a dot; ``max_kb`` (default 512) is at most
    1024.

    Example:

        >>> from nanoapp_sdk import Param, experiment, testing
        >>> @experiment(name="Offset", columns={"x": "V"})
        ... def offset(run, level: float = Param(0.0, unit="V", min=-1, max=1)):
        ...     run.emit(x=level)
        >>> offset.__nanoapp__.spec.parameters[0].unit
        'V'
        >>> testing.start(offset, params={"level": 0.5}).wait().points
        [{'x': 0.5}]
    """

    def __new__(cls, *args, **kwargs) -> typing.Any:
        return super().__new__(
            cls
        )  # typed Any: editors read ``x: float = Param()`` as float

    def __init__(
        self,
        default=_MISSING,
        *,
        unit=None,
        min=None,
        max=None,
        slider=None,
        step=None,
        choices=None,
        choice_labels=None,
        label=None,
        help=None,
        heading=None,
        when=None,
        remember=None,
        suffixes=None,
        max_kb=None,
    ):
        self.default = default
        self.unit = unit
        self.min = min
        self.max = max
        self.slider = slider
        self.step = step
        self.choices = choices
        self.choice_labels = choice_labels
        self.label = label
        self.help = help
        self.heading = heading
        self.line = None  # its Line's number: set by the class
        self.when = when
        self.remember = remember
        self._device = None  # set by ``nanoapp_sdk.device``: the one name it may take
        self.suffixes = suffixes
        self.max_kb = max_kb

    def describe(self, name: str, annotation: type) -> ParamSpec:
        """Return this parameter as a `ParamSpec`, or raise ``DeclarationError``.

        Refused, each with a message naming ``name`` and the fix: an annotation that is
        not float, int, bool, str or File; a default, bound or choice of the wrong type; a
        missing default (a File has none); ``min`` above ``max``; bounds on a bool or
        str; empty ``choices``; a default outside its own bounds or choices; a bound or
        default that is not a finite number; ``unit``, ``label``, ``help`` or ``heading``
        that is not text; a ``when`` that is not ``(name, value)``; ``suffixes`` and
        ``max_kb`` of a File that are wrong.
        """
        optional_type = _optional_of(annotation)
        if optional_type is not None:
            annotation = optional_type
        if typing.get_origin(annotation) is list and typing.get_args(annotation) in (
            (str,),
            (int,),
            (float,),
        ):
            kind = f"list[{typing.get_args(annotation)[0].__name__}]"
        else:
            kind = next((key for key, t in TYPES.items() if annotation is t), None)
        if kind is None:
            raise DeclarationError(
                f"argument '{name}': the type must be float, int, bool or str (or File, for a file; "
                "list[str], list[int] or list[float] for a multi-select), "
                f"not {annotation!r}; write for example '{name}: float'"
            )
        if optional_type is not None and kind not in ("float", "int", "str"):
            raise DeclarationError(
                f"argument '{name}': only a float, int or str can be optional; "
                f"write '{name}: float | None = Param(None)', not '{kind} | None'"
            )

        def refuse(key, problem):
            raise DeclarationError(f"argument '{name}': {key} {problem}")

        heading, folded = self.heading, False
        if isinstance(heading, Heading):
            if not isinstance(heading.folded, bool):
                refuse(
                    "folded",
                    f'must be True or False, for example Heading("Advanced", folded=True); got {heading.folded!r}',
                )
            if heading.members:
                refuse(
                    "heading",
                    "lists members, which only a class can; give heading= to each parameter",
                )
            heading, folded = heading.text, heading.folded
        label = readable(name) if self.label is None else self.label
        texts = {"label": label, "help": self.help, "heading": heading}
        if self.unit is not None and not isinstance(self.unit, str):
            refuse("unit", f'must be text, for example unit="V"; got {self.unit!r}')
        for key in ("label", "help", "heading"):
            if texts[key] is None:
                continue
            example = '"Reference"' if key == "heading" else f'"{key.capitalize()}"'
            try:
                texts[key] = check_text(
                    texts[key], key, example, blank_ok=key != "heading"
                )
            except DeclarationError as error:
                raise DeclarationError(f"argument '{name}': {error}") from None
        when = self._when(name, refuse)
        texts["folded"] = True if folded else None
        if self.remember not in (None, "sample"):
            refuse("remember", f'must be "sample" or left out; got {self.remember!r}')
        if kind == "file":
            if self.remember is not None:
                refuse("remember", "is not for a File parameter; remove remember=")
            return self._describe_file(name, texts, when, refuse)
        for key in ("suffixes", "max_kb"):
            if getattr(self, key) is not None:
                refuse(key, f"is for a File parameter only; remove {key}=")
        if self.default is _MISSING:
            raise DeclarationError(
                f"argument '{name}': needs a default; "
                f"write for example '{name}: {kind} = Param(...)' with a value first"
            )

        if kind in LIST_OF:
            return self._describe_multi(name, kind, texts, when, refuse)
        for key in ("min", "max"):
            if getattr(self, key) is not None and kind in ("bool", "str"):
                refuse(key, f"cannot be set on a {kind} parameter; remove {key}=")

        def convert(key, value):
            if kind_of(value, kind) is None:
                refuse(key, f"must be a {describe_type(kind)}; got {value!r}")
            return float(value) if kind == "float" else value

        if self.default is None and optional_type is None:
            refuse(
                "default",
                f"None needs an optional annotation: write '{name}: {kind} | None'",
            )
        optional = optional_type is not None
        default = None if self.default is None else convert("default", self.default)
        low = None if self.min is None else convert("min", self.min)
        high = None if self.max is None else convert("max", self.max)
        if low is not None and high is not None and low > high:
            refuse("min", f"({low}) is above max ({high}); swap them")
        if self.choices is not None:
            if not isinstance(self.choices, (list, tuple)) or not self.choices:
                refuse("choices", "must be a non-empty list, for example [1, 2]")
            choices = [convert("choices", c) for c in self.choices]
            if default is not None and default not in choices:
                refuse("default", f"{default!r} is not one of the choices {choices}")
            choice_labels = self._choice_labels(choices, convert, refuse)
        else:
            choices = None
            choice_labels = None
            if self.choice_labels is not None:
                refuse("choice_labels", "needs choices; add choices= or remove it")
        if low is not None and default is not None and default < low:
            refuse("default", f"{default} is below min ({low})")
        if high is not None and default is not None and default > high:
            refuse("default", f"{default} is above max ({high})")

        slider, step = self.slider, self.step
        if not (slider is None or isinstance(slider, bool) or slider == "log"):
            refuse("slider", f'must be True or "log"; got {slider!r}')
        if slider and kind not in ("float", "int"):
            refuse("slider", f"is for a float or int parameter, not {kind}")
        if slider and (low is None or high is None):
            refuse("slider", "needs both min= and max=; add them")
        if slider == "log" and low <= 0:
            refuse("slider", "log needs min above 0; write min=0.001 or slider=True")
        if step is not None:
            if kind not in ("float", "int"):
                refuse("step", f"is for a float or int parameter, not {kind}")
            if kind_of(step, kind) is None or step <= 0:
                refuse("step", f"must be a {describe_type(kind)} above 0; got {step!r}")
            step = step if kind == "int" else float(step)
        return ParamSpec(
            name,
            kind,
            unit=self.unit,
            default=default,
            optional=optional,
            min=low,
            max=high,
            slider=("log" if slider == "log" else "linear") if slider else None,
            step=step,
            choices=None if choices is None else tuple(choices),
            choice_labels=choice_labels,
            label=texts["label"],
            help=texts["help"],
            heading=texts["heading"],
            folded=bool(texts["folded"]),
            when=when,
            remember=self.remember,
        )

    def _describe_multi(self, name, kind, texts, when, refuse):
        """The ``ParamSpec`` of a multi-select: ``choices`` and the ticked ``default``."""
        for key in ("unit", "slider", "step"):
            if getattr(self, key) is not None:
                refuse(key, f"cannot be set on a {kind} parameter; remove {key}=")
        element = LIST_OF[kind]
        if not isinstance(self.choices, (list, tuple)) or not self.choices:
            refuse(
                "choices", "must be a non-empty list of the options, example ['X', 'Y']"
            )

        def convert(key, value):
            if kind_of(value, element) is None:
                refuse(key, f"must hold {describe_type(element)}s; got {value!r}")
            return float(value) if element == "float" else value

        options = [convert("choices", c) for c in self.choices]
        if len(set(options)) != len(options):
            refuse("choices", f"lists an option twice; got {options}")
        if not isinstance(self.default, (list, tuple)):
            refuse(
                "default",
                f"must list the options ticked first, example []; got {self.default!r}",
            )
        ticked = [convert("default", v) for v in self.default]
        if any(v not in options for v in ticked):
            refuse("default", f"{ticked} not all among the choices {options}")
        ticked = [c for c in options if c in ticked]
        low, high = self.min, self.max
        for key, count in (("min", low), ("max", high)):
            if count is not None and (
                type(count) is not int or not 0 <= count <= len(options)
            ):
                refuse(
                    key,
                    f"counts the ticked options, 0 to {len(options)}; got {count!r}",
                )
        if low is not None and high is not None and low > high:
            refuse("min", f"({low}) is above max ({high}); swap them")
        if low is not None and len(ticked) < low:
            refuse("default", f"ticks {len(ticked)}, below min ({low})")
        if high is not None and len(ticked) > high:
            refuse("default", f"ticks {len(ticked)}, above max ({high})")
        return ParamSpec(
            name,
            kind,
            default=ticked,
            min=low,
            max=high,
            choices=tuple(options),
            choice_labels=self._choice_labels(options, convert, refuse),
            label=texts["label"],
            help=texts["help"],
            heading=texts["heading"],
            folded=bool(texts["folded"]),
            when=when,
            remember=self.remember,
        )

    def _choice_labels(self, choices, convert, refuse):
        """``choice_labels`` as ``{text form of the choice: text}``, or None when not given."""
        labels = self.choice_labels
        if labels is None:
            return None
        example = 'choice_labels={"up": "Upward", "down": {"en": "Down", "it": "Giu"}}'
        if not isinstance(labels, dict) or not labels:
            refuse(
                "choice_labels", f"must map choices to texts, {example}; got {labels!r}"
            )
        found = {}
        for key, text in labels.items():
            try:
                value = convert("choice_labels", key)
            except DeclarationError:
                value = _MISSING
            if value not in choices:
                refuse(
                    "choice_labels",
                    f"names {key!r}, which is not one of the choices {choices}; "
                    "write the choice itself",
                )
            try:
                found[_choice_key(value)] = check_text(
                    text, f"choice_labels[{key!r}]", '"Upward"', blank_ok=False
                )
            except DeclarationError as error:
                refuse("choice_labels", f"has a bad text: {error}")
        return found

    def _when(self, name: str, refuse):
        """``when``, or None when not given."""
        if self.when is None:
            return None
        example = 'for example when=("use", "fixed") or when=("use", ["a", "b"])'
        when = self.when
        if not isinstance(when, (list, tuple)) or len(when) != 2:
            refuse("when", f"must be (field, value), {example}; got {when!r}")
        other, values = when
        if not isinstance(other, str) or not other:
            refuse(
                "when",
                f"must start with the name of another field, {example}; got {when!r}",
            )
        if other == name:
            refuse("when", "cannot name the field itself; name another field")
        values = list(values) if isinstance(values, (list, tuple)) else [values]
        if not values or not all(
            isinstance(v, (bool, int, float, str))
            and (not isinstance(v, float) or math.isfinite(v))
            for v in values
        ):
            refuse(
                "when",
                f"needs one or more values (text, numbers or True or False), {example}; got {when!r}",
            )
        return When(other, tuple(values))

    def _describe_file(self, name: str, texts: dict, when, refuse) -> ParamSpec:
        if self.default is not _MISSING and self.default is not None:
            raise DeclarationError(
                f"argument '{name}': a File parameter has no default; "
                'write Param(suffixes=(".csv",))'
            )
        for key in ("unit", "min", "max", "slider", "step", "choices", "choice_labels"):
            if getattr(self, key) is not None:
                refuse(key, f"cannot be set on a File parameter; remove {key}=")
        example = 'for example suffixes=(".csv",)'
        suffixes = self.suffixes
        if suffixes is None:
            refuse("suffixes", f"must be given, {example}")
        if not isinstance(suffixes, (list, tuple)) or not suffixes:
            refuse(
                "suffixes",
                f"must be a non-empty tuple of endings, {example}; got {suffixes!r}",
            )
        for suffix in suffixes:
            if (
                not isinstance(suffix, str)
                or len(suffix) < 2
                or not suffix.startswith(".")
                or suffix != suffix.lower()
            ):
                refuse(
                    "suffixes",
                    f"must be lower-case endings that start with a dot, {example}; "
                    f"got {suffix!r}",
                )
        if len(set(suffixes)) != len(suffixes):
            refuse("suffixes", f"lists an ending twice; got {tuple(suffixes)!r}")
        max_kb = DEFAULT_MAX_KB if self.max_kb is None else self.max_kb
        if (
            isinstance(max_kb, bool)
            or not isinstance(max_kb, int)
            or not 1 <= max_kb <= MAX_KB
        ):
            refuse(
                "max_kb", f"must be a whole number from 1 to {MAX_KB}; got {max_kb!r}"
            )
        return ParamSpec(
            name,
            "file",
            suffixes=tuple(suffixes),
            max_kb=max_kb,
            label=texts["label"],
            help=texts["help"],
            heading=texts["heading"],
            folded=bool(texts["folded"]),
            when=when,
        )


def _optional_of(annotation):
    """``T`` for the annotation ``T | None`` (or ``Optional[T]``), else None."""
    if typing.get_origin(annotation) not in (typing.Union, types.UnionType):
        return None
    args = typing.get_args(annotation)
    rest = [a for a in args if a is not type(None)]
    return rest[0] if len(args) == 2 and len(rest) == 1 else None


def _choice_key(value) -> str:
    """A choice as the key of ``choice_labels`` in the manifest (as JSON writes it)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _check_folding(specs: list, where: str) -> None:
    """Refuse (``DeclarationError``) a heading that ``specs`` write both folded and open.

    Headings are told apart by their English text (the name the form uses); ``specs``
    are the parameters and the roles' settings of one experiment. ``where`` starts the
    message.
    """
    seen: dict[str, bool] = {}
    for spec in specs:
        heading = spec.heading
        if heading is None:
            continue
        name = plain(heading)
        folded = spec.folded
        if seen.setdefault(name, folded) != folded:
            raise DeclarationError(
                f"{where}: heading '{name}' is folded in some fields and open in others; "
                f"write Heading('{name}', folded=...) the same way on every field of the heading"
            )


def _check_when(specs: list, where: str) -> list:
    """The specs with each ``when`` checked against the fields it names, or ``DeclarationError``.

    Each ``when`` must name another field of ``specs`` that is not a File, with values
    that fit that field's type (a float field stores them as floats), and no ``when``
    may lead back to itself. ``where`` starts every message, for example
    ``"Settings Source"``.
    """
    by_name = {spec.name: spec for spec in specs}
    checked = []
    for spec in specs:
        when = spec.when
        if when is None:
            checked.append(spec)
            continue
        name, other_name = spec.name, when.name

        def refuse(problem):
            raise DeclarationError(f"{where}: argument '{name}': when {problem}")

        other = by_name.get(other_name)
        if other is None:
            refuse(
                f"names '{other_name}', which is not a field here; "
                f"the fields are: {', '.join(by_name)}"
            )
        if other.type == "file":
            refuse(f"cannot depend on '{other_name}', a File; name another field")
        values = []
        element = LIST_OF.get(other.type, other.type)  # a multi-select: its options
        for value in when.values:
            if kind_of(value, element) is None:
                refuse(
                    f"value {value!r} does not fit '{other_name}', "
                    f"a {describe_type(other.type)}"
                )
            values.append(float(value) if element == "float" else value)
        checked.append(replace(spec, when=When(other_name, tuple(values))))
    for spec in checked:
        trail, current = [spec.name], spec
        while current.when is not None:
            current = by_name[current.when.name]
            if current.name == spec.name:
                raise DeclarationError(
                    f"{where}: fields {', '.join(trail)} show only when each other has "
                    "a value: a 'when' cannot loop"
                )
            if current.name in trail:
                break
            trail.append(current.name)
    return checked


class Params:
    """Parameters made by a loop: ``flags = Params({"in1": Param(False), ...})``.

    Each entry becomes a parameter of the class, in the mapping's order, the key as its
    name and the type of its default. The mapping must be the same at every import. Read
    as ``self.in1`` and as ``self.flags["in1"]``.

    Example:

        >>> from nanoapp_sdk import Experiment, Param, Params, experiment
        >>> @experiment(name="Many", columns={"x": ""})
        ... class Many(Experiment):
        ...     flags = Params({f"in{i}": Param(False) for i in (1, 2)})
        ...     def measure(self, run): ...
        >>> [p.name for p in Many.__nanoapp__.spec.parameters]
        ['in1', 'in2']
    """

    def __init__(self, mapping):
        if not isinstance(mapping, dict) or not all(
            isinstance(param, Param) for param in mapping.values()
        ):
            raise DeclarationError(
                'Params needs a dict of Param(...): {"in1": Param(False)}'
            )
        self.mapping = dict(mapping)


class _Block:
    """What ``Settings.under`` returns: a settings class placed in a class's body."""

    def __init__(self, settings, heading, prefix):
        self.settings, self.heading, self.prefix = settings, heading, prefix

    def specs(self) -> list:
        """The settings' fields as parameters: renamed by the prefix, under the heading."""
        heading = (
            self.heading if isinstance(self.heading, Heading) else Heading(self.heading)
        )
        text = check_text(heading.text, "heading", '"Reference"', blank_ok=False)
        found = self.settings.describe()

        def named(name):
            return f"{self.prefix}_{name}" if self.prefix else name

        return [
            replace(
                spec,
                name=named(spec.name),
                heading=text if spec.heading is None else spec.heading,
                folded=heading.folded if spec.heading is None else spec.folded,
                when=spec.when and When(named(spec.when.name), spec.when.values),
            )
            for spec in found
        ]


class Settings:
    """A class of ``Param`` fields that a role carries: its own settings.

    Write a subclass whose attributes are ``Param`` with a type each, as for an
    experiment's arguments. ``describe()`` lists them as `ParamSpec`s, in class order
    (``when`` may name another field of the same class). ``from_values(dict)`` checks a
    dict of values like ``check_values`` and returns an object with one attribute per
    field that shows; a hidden field has none. A ``File`` is not allowed here.

    Example:

        >>> from nanoapp_sdk import Param
        >>> from nanoapp_sdk.declare.params import Settings
        >>> class Source(Settings):
        ...     use: str = Param("fixed", choices=("fixed", "inner"))
        ...     value: float = Param(0.0, unit="V", when=("use", "fixed"))
        >>> [spec.name for spec in Source.describe()]
        ['use', 'value']
        >>> Source.from_values({"value": 0.5}).value
        0.5
        >>> Source.from_values({"use": "inner"}).as_dict()
        {'use': 'inner'}
    """

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        for key, value in vars(cls).items():
            if not isinstance(value, Param):
                continue
            if key.startswith("_"):
                reason = "starts with an underscore, which Settings keeps for itself"
            elif hasattr(Settings, key):
                reason = "has the name of an attribute of Settings"
            else:
                continue
            raise DeclarationError(
                f"Settings {cls.__name__}: field '{key}' {reason}; rename the field"
            )

    @classmethod
    def _fields(cls) -> dict:
        """The ``Param`` attributes by name, base classes first, in class order."""
        found = {}
        for klass in reversed(cls.__mro__):
            for key, value in vars(klass).items():
                if isinstance(value, Param):
                    found[key] = value
        return found

    @classmethod
    def describe(cls) -> list[ParamSpec]:
        """The fields as `ParamSpec`s, or ``DeclarationError`` naming the class and field."""
        where = f"Settings {cls.__name__}"
        try:
            hints = typing.get_type_hints(cls)
        except Exception as error:
            raise DeclarationError(
                f"{where}: a field's type cannot be read ({error}); write it as float, "
                "int, bool or str"
            ) from None
        specs = []
        for name, param in cls._fields().items():
            if name not in hints:
                raise DeclarationError(
                    f"{where}: field '{name}' has no type; write '{name}: float = Param(...)'"
                )
            if hints[name] is File:
                raise DeclarationError(
                    f"{where}: argument '{name}': a File is not allowed in settings; "
                    "make it a parameter of the experiment"
                )
            try:
                specs.append(param.describe(name, hints[name]))
            except DeclarationError as error:
                raise DeclarationError(f"{where}: {error}") from None
        return _check_when(specs, where)

    @classmethod
    def under(cls, heading, prefix: str | None = None) -> _Block:
        """Place these fields in a class's body under ``heading`` (a ``Heading`` or text).

        ``reference = Reference.under("Reference")`` puts the fields into the experiment
        as parameters, read as ``self.reference.frequency``. The fields keep their names,
        which must be unique in the experiment; a block used twice takes ``prefix="b"``
        (the fields become ``b_frequency``...).
        """
        if prefix is not None and not str(prefix).isidentifier():
            raise DeclarationError(f'prefix must be a name like "b"; got {prefix!r}')
        return _Block(cls, heading, prefix)

    @classmethod
    def from_values(cls, values: dict | None = None):
        """Check ``values`` against the fields and return the settings, or ``ParameterError``."""
        checked = fill_values(cls.describe(), values)
        settings = cls.__new__(cls)
        settings.__dict__.update(checked)
        return settings

    def as_dict(self) -> dict:
        """The values of the fields that show, in field order."""
        return dict(self.__dict__)

    def __getattribute__(self, name):
        if (
            not name.startswith("_")
            and name in type(self)._fields()
            and name not in object.__getattribute__(self, "__dict__")
        ):
            raise AttributeError(
                f"{type(self).__name__} has no value for '{name}': it shows only when "
                "its 'when' condition holds"
            )
        return object.__getattribute__(self, name)

    def __setattr__(self, name, value):
        raise AttributeError(
            f"{type(self).__name__} is read-only: cannot set '{name}'; "
            "make a new one with from_values"
        )

    def __delattr__(self, name):
        raise AttributeError(
            f"{type(self).__name__} is read-only: cannot delete '{name}'"
        )

    def __eq__(self, other):
        if type(other) is not type(self):
            return NotImplemented
        return self.__dict__ == other.__dict__

    def __hash__(self):
        return hash((type(self), repr(self.__dict__)))  # a multi-select holds a list

    def __repr__(self):
        return f"{type(self).__name__}({self.__dict__!r})"
