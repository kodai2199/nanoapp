"""Parameters: what the operator may set, and the rules that accept or refuse a value.

The rules work on plain data (the same dictionaries the manifest holds), so the app
can check a value without loading the plugin. They exist once: the form, the run and
the dev mode all use ``check_values``.

A parameter as plain data::

    {"name": "vds", "type": "float", "unit": "V", "default": 0.1, "min": -1.0, "max": 1.0}

Keys, in this order: ``name``, ``type`` (``"float"``, ``"int"``, ``"bool"`` or ``"str"``),
``unit``, ``default``, ``min``, ``max``, ``choices``, ``choice_labels``, ``label``, ``help``, ``group``,
``folded``, ``when``. Only ``name``, ``type`` and ``default`` are always there; the others appear only
when the author gave them. For a ``float`` parameter, ``default``, ``min``, ``max`` and
``choices`` are stored as floats.

``group`` is a heading (text, or one text per language) under which the form collects
fields; a ``Group(text, folded=True)`` also says the group starts folded, which adds
``"folded": true`` right after ``group`` (the key is absent for any other group, which
starts open). ``when`` is ``{"name": other, "values": [...]}``: the field shows, and is checked
and recorded, only when the field called ``other`` has one of those values.

A file parameter (annotation ``File``) has no default::

    {"name": "voltages", "type": "file", "suffixes": [".csv"], "max_kb": 512}

Keys, in this order: ``name``, ``type``, ``suffixes``, ``max_kb``, ``label``, ``help``,
``group`` (and ``folded``), ``when``. Its value is a ``File``.
"""

from __future__ import annotations

import base64
import binascii
import copy
import hashlib
import math
import types
import typing
import unicodedata
from collections.abc import Callable, Iterator, Mapping

from nanoapp_sdk._text import check_text, plain, readable
from nanoapp_sdk.errors import DeclarationError, ParameterError

__all__ = [
    "File",
    "Group",
    "Param",
    "ParamSpec",
    "Settings",
    "check_each",
    "check_value",
    "check_values",
    "resolve",
]

_MISSING = object()  # Param(...) written without a default
DEFAULT_MAX_KB = (
    512  # the largest file a File parameter takes, unless it says otherwise
)
MAX_KB = 1024  # the hard ceiling for any file


class File:
    """A file chosen by the operator, as a parameter's value: its name and its bytes.

    ``File(name, data)``; ``name`` is a plain file name (no folders, no control
    characters, something before the suffix), else ``ParameterError``. ``.text`` is the content as UTF-8 text (a leading byte-order
    mark is dropped; anything else raises ``ParameterError``), ``.sha256`` the hex hash
    of the bytes and ``.size`` their number.

    Example:

        >>> from nanoapp_sdk import File
        >>> file = File("v.csv", b"1,2\\n")
        >>> file.text, file.size
        ('1,2\\n', 4)
        >>> file.sha256[:8]
        '52186c93'
    """

    __slots__ = ("name", "data")

    def __init__(self, name: str, data: bytes):
        if not isinstance(name, str) or not name:
            raise TypeError(f"a File needs a name, text; got {name!r}")
        if not isinstance(data, (bytes, bytearray)):
            raise TypeError(
                f"a File needs its data as bytes; got {type(data).__name__}"
            )
        problem = file_name_problem(name)
        if problem:
            raise ParameterError(
                f"file name {name!r} {problem}; give the file's name, not its path, "
                "for example 'voltages.csv'"
            )
        self.name = name
        self.data = bytes(data)

    @property
    def text(self) -> str:
        try:
            return self.data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ParameterError(f"file '{self.name}' is not UTF-8 text") from None

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()

    @property
    def size(self) -> int:
        return len(self.data)

    def __eq__(self, other):
        if not isinstance(other, File):
            return NotImplemented
        return (self.name, self.data) == (other.name, other.data)

    def __hash__(self):
        return hash((self.name, self.data))

    def __repr__(self):
        return f"File({self.name!r}, {self.size} bytes)"


_FORBIDDEN = frozenset('<>:"|?*')
_RESERVED = frozenset(
    ["CON", "PRN", "AUX", "NUL"]
    + [f"{device}{n}" for device in ("COM", "LPT") for n in range(1, 10)]
)


def file_name_problem(name: str) -> str | None:
    """Why ``name`` is not a plain file name, or None when it is."""
    if not name:
        return "is empty"
    if "/" in name or "\\" in name:
        return "has a folder separator"
    if name in (".", ".."):
        return "is a folder reference"
    if len(name) > 1 and name[0].isascii() and name[0].isalpha() and name[1] == ":":
        return "starts with a drive letter"
    if any(unicodedata.category(char) == "Cc" for char in name):
        return "has a control character"
    if "." in name and not name[: name.rfind(".")]:
        return "has nothing before its suffix"
    if any(char in _FORBIDDEN for char in name):
        return 'has a character some systems cannot save (one of <>:"|?*)'
    if name[-1] in ". ":
        return "ends with a dot or a space"
    if name.split(".")[0].rstrip(" ").upper() in _RESERVED:
        return "is a name Windows keeps for devices"
    return None


class Group:
    """A heading of the form that says whether its fields start folded.

    ``Group(text, folded=False)``; ``text`` is the heading (text, or one text per
    language, as ``Param(group=...)`` takes it). Give it as ``group=`` of a ``Param``
    or of a role's settings. A group written as plain text starts open; a ``Group``
    with ``folded=True`` starts folded, and the operator can open it. Every field of
    one experiment that names the same group must agree on ``folded``.

    Example:

        >>> from nanoapp_sdk import Group, Param
        >>> spec = Param(1.0, group=Group("Advanced", folded=True)).describe("x", float)
        >>> spec["group"], spec["folded"]
        ('Advanced', True)
    """

    __slots__ = ("text", "folded")

    def __init__(self, text, folded: bool = False):
        self.text = text
        self.folded = folded

    def __eq__(self, other):
        if not isinstance(other, Group):
            return NotImplemented
        return (self.text, self.folded) == (other.text, other.folded)

    def __hash__(self):
        return hash(repr((self.text, self.folded)))

    def __repr__(self):
        return f"Group({self.text!r}, folded={self.folded!r})"


TYPES = {"float": float, "int": int, "bool": bool, "str": str, "file": File}


class Param:
    """One field of an experiment's form, written as the default of an argument.

    ``Param(default, unit=, min=, max=, choices=, choice_labels=, label=, help=, group=, when=, remember=)``. The
    type comes from the argument's annotation (``float``, ``int``, ``bool``, ``str`` or
    ``File``).

    ``label`` names the field, a text or one text per language; without one the argument's name
    is made readable (``vg_start`` shows as "Vg start").

    ``group`` is a heading the form puts the field under: text, one text per language,
    or a ``Group`` (which can say the group starts folded). ``when=(other, value)`` (or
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
        >>> offset.__nanoapp__.parameters[0]["unit"]
        'V'
        >>> testing.start(offset, params={"level": 0.5}).wait().points
        [{'x': 0.5}]
    """

    def __init__(
        self,
        default=_MISSING,
        *,
        unit=None,
        min=None,
        max=None,
        choices=None,
        choice_labels=None,
        label=None,
        help=None,
        group=None,
        when=None,
        remember=None,
        suffixes=None,
        max_kb=None,
    ):
        self.default = default
        self.unit = unit
        self.min = min
        self.max = max
        self.choices = choices
        self.choice_labels = choice_labels
        self.label = label
        self.help = help
        self.group = group
        self.when = when
        self.remember = remember
        self._device = None  # set by ``nanoapp_sdk.device``: the one name it may take
        self.suffixes = suffixes
        self.max_kb = max_kb

    def describe(self, name: str, annotation: type) -> dict:
        """Return this parameter as plain data, or raise ``DeclarationError``.

        Refused, each with a message naming ``name`` and the fix: an annotation that is
        not float, int, bool, str or File; a default, bound or choice of the wrong type; a
        missing default (a File has none); ``min`` above ``max``; bounds on a bool or
        str; empty ``choices``; a default outside its own bounds or choices; a bound or
        default that is not a finite number; ``unit``, ``label``, ``help`` or ``group``
        that is not text; a ``when`` that is not ``(name, value)``; ``suffixes`` and
        ``max_kb`` of a File that are wrong.
        """
        optional_type = _optional_of(annotation)
        if optional_type is not None:
            annotation = optional_type
        kind = next((key for key, t in TYPES.items() if annotation is t), None)
        if kind is None:
            raise DeclarationError(
                f"argument '{name}': the type must be float, int, bool or str (or File, for a file), "
                f"not {annotation!r}; write for example '{name}: float'"
            )
        if optional_type is not None and kind not in ("float", "int", "str"):
            raise DeclarationError(
                f"argument '{name}': only a float, int or str can be optional; "
                f"write '{name}: float | None = Param(None)', not '{kind} | None'"
            )

        def refuse(key, problem):
            raise DeclarationError(f"argument '{name}': {key} {problem}")

        group, folded = self.group, False
        if isinstance(group, Group):
            if not isinstance(group.folded, bool):
                refuse(
                    "folded",
                    f'must be True or False, for example Group("Advanced", folded=True); got {group.folded!r}',
                )
            group, folded = group.text, group.folded
        label = readable(name) if self.label is None else self.label
        texts = {"label": label, "help": self.help, "group": group}
        if self.unit is not None and not isinstance(self.unit, str):
            refuse("unit", f'must be text, for example unit="V"; got {self.unit!r}')
        for key in ("label", "help", "group"):
            if texts[key] is None:
                continue
            example = '"Reference"' if key == "group" else f'"{key.capitalize()}"'
            try:
                texts[key] = check_text(
                    texts[key], key, example, blank_ok=key != "group"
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

        for key in ("min", "max"):
            if getattr(self, key) is not None and kind in ("bool", "str"):
                refuse(key, f"cannot be set on a {kind} parameter; remove {key}=")

        def convert(key, value):
            if _kind_of(value, kind) is None:
                refuse(key, f"must be a {_describe_type(kind)}; got {value!r}")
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

        spec = {"name": name, "type": kind}
        for key, value in (
            ("unit", self.unit),
            ("default", default),
            ("optional", True if optional else None),
            ("min", low),
            ("max", high),
            ("choices", choices),
            ("choice_labels", choice_labels),
            ("label", texts["label"]),
            ("help", texts["help"]),
            ("group", texts["group"]),
            ("folded", texts["folded"]),
            ("when", when),
            ("remember", self.remember),
        ):
            if value is not None:
                spec[key] = value
        return ParamSpec(spec)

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
        """``when`` as ``{"name": other, "values": [...]}``, or None when not given."""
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
        return {"name": other, "values": values}

    def _describe_file(self, name: str, texts: dict, when, refuse) -> dict:
        if self.default is not _MISSING and self.default is not None:
            raise DeclarationError(
                f"argument '{name}': a File parameter has no default; "
                'write Param(suffixes=(".csv",))'
            )
        for key in ("unit", "min", "max", "choices", "choice_labels"):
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
        spec = {
            "name": name,
            "type": "file",
            "suffixes": list(suffixes),
            "max_kb": max_kb,
        }
        for key, value in (
            ("label", texts["label"]),
            ("help", texts["help"]),
            ("group", texts["group"]),
            ("folded", texts["folded"]),
            ("when", when),
        ):
            if value is not None:
                spec[key] = value
        return ParamSpec(spec)


def _optional_of(annotation):
    """``T`` for the annotation ``T | None`` (or ``Optional[T]``), else None."""
    if typing.get_origin(annotation) not in (typing.Union, types.UnionType):
        return None
    args = typing.get_args(annotation)
    rest = [a for a in args if a is not type(None)]
    return rest[0] if len(args) == 2 and len(rest) == 1 else None


def _kind_of(value, kind: str):
    """``kind`` if ``value`` is acceptable for that type (floats must be finite), else None."""
    if kind == "bool":
        ok = isinstance(value, bool)
    elif kind == "int":
        ok = isinstance(value, int) and not isinstance(value, bool)
    elif kind == "float":
        ok = isinstance(value, (int, float)) and not isinstance(value, bool)
        try:
            ok = ok and math.isfinite(value)
        except OverflowError:  # an int too large for a float
            ok = False
    else:
        ok = isinstance(value, str)
    return kind if ok else None


def _choice_key(value) -> str:
    """A choice as the key of ``choice_labels`` in the manifest (as JSON writes it)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _describe_type(kind: str) -> str:
    return {
        "float": "finite number",
        "int": "whole number",
        "bool": "True or False",
        "str": "text",
    }[kind]


def check_value(spec: dict, value):
    """Return ``value`` as the parameter's type, or raise ``ParameterError`` naming it.

    float accepts an int or a finite float and returns a float. int accepts an int only.
    bool accepts True or False only; a bool is never accepted as a number. str accepts
    text. Then ``min``, ``max`` (both inclusive) and ``choices`` are applied. A file
    accepts a ``File`` or a dict ``{"name", "data", "sha256"?}`` and returns a ``File``.

    Example:

        >>> from nanoapp_sdk import ParameterError
        >>> from nanoapp_sdk.declare.params import check_value
        >>> vds = {"name": "vds", "type": "float", "default": 0.1, "min": -1.0, "max": 1.0}
        >>> check_value(vds, 1)
        1.0
        >>> try:
        ...     check_value(vds, 5.0)
        ... except ParameterError:
        ...     print("refused: above the maximum")
        refused: above the maximum
    """
    name, kind = spec["name"], spec["type"]
    if kind == "file":
        return _check_file(spec, value)
    if value is None and spec.get("optional"):
        return None
    if _kind_of(value, kind) is None:
        raise ParameterError(
            f"parameter '{name}' must be a {_describe_type(kind)}; got {value!r}"
        )
    if kind == "float":
        value = float(value)
    low, high = spec.get("min"), spec.get("max")
    if low is not None and high is not None and not low <= value <= high:
        raise ParameterError(
            f"parameter '{name}' must be between {low} and {high}; got {value!r}"
        )
    if low is not None and value < low:
        raise ParameterError(
            f"parameter '{name}' must be at least {low}; got {value!r}"
        )
    if high is not None and value > high:
        raise ParameterError(
            f"parameter '{name}' must be at most {high}; got {value!r}"
        )
    choices = spec.get("choices")
    if choices is not None and value not in choices:
        allowed = ", ".join(str(c) for c in choices)
        raise ParameterError(
            f"parameter '{name}' must be one of: {allowed}; got {value!r}"
        )
    return value


def _too_big(name: str, size: int, max_kb: int) -> ParameterError:
    """The refusal of a file of ``size`` bytes above ``max_kb`` (1 kB is 1024 bytes).

    Sizes read in kB or MB; when the rounded size would read like the limit, both are
    given in bytes.
    """
    if round(size / 1024, 1) <= max_kb:
        return ParameterError(
            f"parameter '{name}' is {size} bytes; the largest is {max_kb} kB "
            f"({max_kb * 1024} bytes; 1 kB is 1024 bytes)"
        )
    shown = (
        f"{size / (1024 * 1024):.1f} MB"
        if size >= 1024 * 1024
        else f"{size / 1024:.1f} kB"
    )
    return ParameterError(f"parameter '{name}' is {shown}; the largest is {max_kb} kB")


def _check_file(spec: dict, value) -> File:
    """``value`` as a ``File`` that fits the file parameter ``spec``, or ``ParameterError``."""
    name = spec["name"]
    limit = spec["max_kb"] * 1024
    if isinstance(value, dict):
        data, given = value.get("data"), value.get("sha256")
        if isinstance(data, str):
            padding = len(data) - len(data.rstrip("="))
            if len(data) * 3 // 4 > limit + 2:  # 2: what the padding may take off
                raise _too_big(
                    name, len(data) * 3 // 4 - min(padding, 2), spec["max_kb"]
                )
            try:
                data = base64.b64decode(data, validate=True)
            except (binascii.Error, ValueError):
                raise ParameterError(
                    f"parameter '{name}': the file's data is not valid base64"
                ) from None
        if (
            not isinstance(value.get("name"), str)
            or not value["name"]
            or not isinstance(data, (bytes, bytearray))
        ):
            raise ParameterError(
                f"parameter '{name}' needs a file: a dict with the file's 'name' (text) "
                "and 'data' (bytes or base64 text)"
            )
        try:
            value = File(value["name"], data)
        except ParameterError as error:
            raise ParameterError(f"parameter '{name}': {error}") from None
        if given is not None:
            if not isinstance(given, str):
                raise ParameterError(
                    f"parameter '{name}': the sha256 must be 64 hex digits (text); "
                    f"got {given!r}"
                )
            if given.lower() != value.sha256:
                raise ParameterError(
                    f"parameter '{name}': the sha256 of {value.name} does not match "
                    "its data"
                )
    elif not isinstance(value, File):
        raise ParameterError(f"parameter '{name}' must be a file; got {value!r}")
    suffixes = spec["suffixes"]
    if not value.name.lower().endswith(tuple(suffixes)):
        raise ParameterError(
            f"parameter '{name}' must be a {' or '.join(suffixes)} file; got {value.name}"
        )
    if value.size > limit:
        raise _too_big(name, value.size, spec["max_kb"])
    return value


def _matches(value, values) -> bool:
    """``value`` is one of ``values``, type included.

    A bool, a number and a text never match one another (``True`` is not ``1``, ``"1"``
    is not ``1``); an int matches an equal float.
    """

    def family(item):
        return (
            "bool"
            if isinstance(item, bool)
            else ("text" if isinstance(item, str) else "number")
        )

    return any(family(item) == family(value) and item == value for item in values)


class ParamSpec(Mapping):
    """One parameter as the manifest holds it: its table, read-only.

    It reads like the dictionary in the module's docstring (``spec["name"]``,
    ``spec.get("when")``) and compares equal to it. What a parameter decides lives here:
    ``applies`` says whether its ``when`` lets it show, and ``to_data`` gives the plain
    table a manifest or a message writes.

    Example:

        >>> use = ParamSpec({"name": "use", "type": "str", "default": "fixed"})
        >>> value = ParamSpec({"name": "value", "type": "float", "default": 1.0,
        ...                    "when": {"name": "use", "values": ["fixed"]}})
        >>> value.applies({"use": "fixed"}), value.applies({"use": "inner"})
        (True, False)
        >>> use.applies({})
        True
    """

    __slots__ = ("_data",)

    def __init__(self, data: Mapping):
        self._data = copy.deepcopy(dict(data))

    def __getitem__(self, key):
        return self._data[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    def __repr__(self) -> str:
        return f"ParamSpec({self._data!r})"

    def to_data(self) -> dict:
        """The plain table, a copy."""
        return copy.deepcopy(self._data)

    def applies(self, shown: Mapping[str, object]) -> bool:
        """True when this parameter has no ``when``, or the field it names is in
        ``shown`` (name -> value of the fields shown so far) with one of its values."""
        when = self._data.get("when")
        if when is None:
            return True
        return when["name"] in shown and _matches(shown[when["name"]], when["values"])


def resolve(specs, value_of: Callable) -> dict:
    """``{name: (value, problem)}`` for the parameters shown, in ``specs`` order.

    The one place ``when`` is followed, for the SDK, the core and the CLI. A parameter is
    asked for (``value_of(spec) -> (value, problem)``) only after the field its ``when``
    names, and only when that field is shown with one of the listed values; one that
    stays hidden is left out. ``value`` is what the others' ``when`` compare against (a
    bad value counts as its default), ``problem`` whatever ``value_of`` reports about it.
    A ``when`` that loops or names nothing hides its field (declarations refuse both).

    Example:

        >>> from nanoapp_sdk.declare.params import resolve
        >>> use = {"name": "use", "type": "str", "default": "fixed"}
        >>> value = {"name": "value", "type": "float", "default": 1.0,
        ...          "when": {"name": "use", "values": ["fixed"]}}
        >>> list(resolve([use, value], lambda spec: (spec["default"], None)))
        ['use', 'value']
        >>> list(resolve([use, value], lambda spec: ("inner", None)))
        ['use']
    """
    specs = [spec if isinstance(spec, ParamSpec) else ParamSpec(spec) for spec in specs]
    by_name = {spec["name"]: spec for spec in specs}
    found: dict = {}

    def visit(spec):
        name = spec["name"]
        if name in found:
            return found[name]
        found[name] = None  # a loop shows nothing
        when = spec.get("when")
        if when is not None:
            other = by_name.get(when["name"])
            seen = visit(other) if other is not None else None
            if seen is None or not spec.applies({when["name"]: seen[0]}):
                return None
        found[name] = value_of(spec)
        return found[name]

    for spec in specs:
        visit(spec)
    return {
        spec["name"]: found[spec["name"]]
        for spec in specs
        if found[spec["name"]] is not None
    }


def check_values(specs, given: dict | None) -> dict:
    """Return each parameter's value: the one given, or its default.

    ``specs`` is a sequence of parameters. A name in ``given`` that is no parameter is
    refused with ``ParameterError`` naming it and the real names. The result keeps the
    order of ``specs``. A file parameter has no default: without a value it is refused.
    A parameter whose ``when`` is false is left out: not checked, not defaulted, and a
    value given for it is ignored. The condition looks at the final value of the other
    field, given or default.

    Example:

        >>> from nanoapp_sdk.declare.params import check_values
        >>> vds = {"name": "vds", "type": "float", "default": 0.1, "min": -1.0, "max": 1.0}
        >>> check_values([vds], None)
        {'vds': 0.1}
        >>> check_values([vds], {"vds": 0.5})
        {'vds': 0.5}
        >>> use = {"name": "use", "type": "str", "default": "fixed"}
        >>> value = {"name": "value", "type": "float", "default": 1.0,
        ...          "when": {"name": "use", "values": ["fixed"]}}
        >>> check_values([use, value], {"use": "inner"})
        {'use': 'inner'}
    """
    given = {} if given is None else given
    specs = list(specs)
    names = [spec["name"] for spec in specs]
    for key in given:
        if key not in names:
            raise ParameterError(
                f"unknown parameter '{key}'; the parameters are: {', '.join(names)}"
            )
    for spec in specs:
        when = spec.get("when")
        if when is not None and when["name"] not in names:
            raise ParameterError(
                f"parameter '{spec['name']}' shows only when '{when['name']}' has a value, "
                f"but there is no such parameter; the parameters are: "
                f"{', '.join(names)}"
            )

    def take(spec):
        name = spec["name"]
        if name in given:
            return check_value(spec, given[name]), None
        if spec["type"] == "file":
            raise ParameterError(f"parameter '{name}' needs a file")
        return spec.get("default"), None

    return {name: value for name, (value, _) in resolve(specs, take).items()}


def check_each(specs, given: dict) -> tuple:
    """Check every one of ``specs`` on its own: ``(values, [(name, message)])``.

    ``check_values`` stops at the first fault without saying which value it was; a form
    needs the field at fault, and all of them. An unknown name is a problem on itself;
    a parameter whose ``when`` does not hold is left out, and a value given for it is
    ignored, as ``check_values`` does; a file parameter with no value is a problem on
    itself. A bad value is a problem on its parameter, which then counts as its default
    (None for a file).

    Example:

        >>> from nanoapp_sdk.declare.params import check_each
        >>> n = {"name": "n", "type": "int", "default": 1, "min": 0}
        >>> check_each([n], {"n": -1})
        ({'n': 1}, [('n', "parameter 'n' must be at least 0; got -1")])
    """
    names = [spec["name"] for spec in specs]
    problems = [
        (key, f"unknown parameter '{key}'; parameters are: {', '.join(names)}")
        for key in given
        if key not in names
    ]

    def take(spec):
        name = spec["name"]
        if name in given:
            try:
                return check_value(spec, given[name]), None
            except ParameterError as error:
                problems.append((name, str(error)))
                return spec.get("default"), str(error)
        if spec["type"] == "file":
            message = f"parameter '{name}' needs a file"
            problems.append((name, message))
            return None, message
        return spec.get("default"), None

    values = {name: value for name, (value, _) in resolve(specs, take).items()}
    return values, problems


def _check_folding(specs: list, where: str) -> None:
    """Refuse (``DeclarationError``) a group that ``specs`` write both folded and open.

    Groups are told apart by their English text (the name the form uses); ``specs``
    are the parameters and the roles' settings of one experiment. ``where`` starts the
    message.
    """
    seen: dict[str, bool] = {}
    for spec in specs:
        group = spec.get("group")
        if group is None:
            continue
        name = plain(group)
        folded = bool(spec.get("folded"))
        if seen.setdefault(name, folded) != folded:
            raise DeclarationError(
                f"{where}: group '{name}' is folded in some fields and open in others; "
                f"write Group('{name}', folded=...) the same way on every field of the group"
            )


def _check_when(specs: list, where: str) -> list:
    """The specs with each ``when`` checked against the fields it names, or ``DeclarationError``.

    Each ``when`` must name another field of ``specs`` that is not a File, with values
    that fit that field's type (a float field stores them as floats), and no ``when``
    may lead back to itself. ``where`` starts every message, for example
    ``"Settings Source"``.
    """
    by_name = {spec["name"]: spec for spec in specs}
    checked = []
    for spec in specs:
        when = spec.get("when")
        if when is None:
            checked.append(spec)
            continue
        name, other_name = spec["name"], when["name"]

        def refuse(problem):
            raise DeclarationError(f"{where}: argument '{name}': when {problem}")

        other = by_name.get(other_name)
        if other is None:
            refuse(
                f"names '{other_name}', which is not a field here; "
                f"the fields are: {', '.join(by_name)}"
            )
        if other["type"] == "file":
            refuse(f"cannot depend on '{other_name}', a File; name another field")
        values = []
        for value in when["values"]:
            if _kind_of(value, other["type"]) is None:
                refuse(
                    f"value {value!r} does not fit '{other_name}', "
                    f"a {_describe_type(other['type'])}"
                )
            values.append(float(value) if other["type"] == "float" else value)
        checked.append(
            ParamSpec({**spec, "when": {"name": other_name, "values": values}})
        )
    for spec in checked:
        trail, current = [spec["name"]], spec
        while current.get("when") is not None:
            current = by_name[current["when"]["name"]]
            if current["name"] == spec["name"]:
                raise DeclarationError(
                    f"{where}: fields {', '.join(trail)} show only when each other has "
                    "a value: a 'when' cannot loop"
                )
            if current["name"] in trail:
                break
            trail.append(current["name"])
    return checked


class Settings:
    """A class of ``Param`` fields that a role carries: its own settings.

    Write a subclass whose attributes are ``Param`` with a type each, as for an
    experiment's arguments. ``describe()`` lists them as plain data, in class order
    (``when`` may name another field of the same class). ``from_values(dict)`` checks a
    dict of values like ``check_values`` and returns an object with one attribute per
    field that shows; a hidden field has none. A ``File`` is not allowed here.

    Example:

        >>> from nanoapp_sdk import Param
        >>> from nanoapp_sdk.declare.params import Settings
        >>> class Source(Settings):
        ...     use: str = Param("fixed", choices=("fixed", "inner"))
        ...     value: float = Param(0.0, unit="V", when=("use", "fixed"))
        >>> [spec["name"] for spec in Source.describe()]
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
    def describe(cls) -> list:
        """The fields as plain data, or ``DeclarationError`` naming the class and field."""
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
    def from_values(cls, values: dict | None = None):
        """Check ``values`` against the fields and return the settings, or ``ParameterError``."""
        checked = check_values(cls.describe(), values)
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
        return hash((type(self), tuple(self.__dict__.items())))

    def __repr__(self):
        return f"{type(self).__name__}({self.__dict__!r})"
