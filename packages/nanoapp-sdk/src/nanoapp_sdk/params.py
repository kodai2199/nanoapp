"""Parameters: what the operator may set, and the rules that accept or refuse a value.

The rules work on plain data (the same dictionaries the manifest holds), so the app
can check a value without loading the plugin. They exist once: the form, the run and
the dev mode all use ``check_values``.

A parameter as plain data::

    {"name": "vds", "type": "float", "unit": "V", "default": 0.1, "min": -1.0, "max": 1.0}

Keys, in this order: ``name``, ``type`` (``"float"``, ``"int"``, ``"bool"`` or ``"str"``),
``unit``, ``default``, ``min``, ``max``, ``choices``, ``label``, ``help``. Only ``name``,
``type`` and ``default`` are always there; the others appear only when the author gave them.
For a ``float`` parameter, ``default``, ``min``, ``max`` and ``choices`` are stored as floats.
"""

from __future__ import annotations

import math

from ._text import check_text
from .errors import DeclarationError, ParameterError

__all__ = ["Param", "check_value", "check_values"]

TYPES = {"float": float, "int": int, "bool": bool, "str": str}


class Param:
    """One field of an experiment's form, written as the default of an argument.

    ``Param(default, unit=, min=, max=, choices=, label=, help=)``. The type comes from
    the argument's annotation (``float``, ``int``, ``bool`` or ``str``).

    Example:

        >>> from nanoapp_sdk import Param, experiment, testing
        >>> @experiment(name="Offset", columns={"x": "V"})
        ... def offset(run, level: float = Param(0.0, unit="V", min=-1, max=1)):
        ...     run.emit(x=level)
        >>> offset.__nanoapp__.parameters[0]["unit"]
        'V'
        >>> testing.run(offset, params={"level": 0.5}).points
        [{'x': 0.5}]
    """

    def __init__(
        self,
        default,
        *,
        unit=None,
        min=None,
        max=None,
        choices=None,
        label=None,
        help=None,
    ):
        self.default = default
        self.unit = unit
        self.min = min
        self.max = max
        self.choices = choices
        self.label = label
        self.help = help

    def describe(self, name: str, annotation: type) -> dict:
        """Return this parameter as plain data, or raise ``DeclarationError``.

        Refused, each with a message naming ``name`` and the fix: an annotation that is
        not float, int, bool or str; a default, bound or choice of the wrong type; ``min``
        above ``max``; bounds on a bool or str; empty ``choices``; a default outside its
        own bounds or choices; a bound or default that is not a finite number; ``unit``,
        ``label`` or ``help`` that is not text.
        """
        kind = next((key for key, t in TYPES.items() if annotation is t), None)
        if kind is None:
            raise DeclarationError(
                f"argument '{name}': the type must be float, int, bool or str, "
                f"not {annotation!r}; write for example '{name}: float'"
            )

        def refuse(key, problem):
            raise DeclarationError(f"argument '{name}': {key} {problem}")

        texts = {"label": self.label, "help": self.help}
        if self.unit is not None and not isinstance(self.unit, str):
            refuse("unit", f'must be text, for example unit="V"; got {self.unit!r}')
        for key in ("label", "help"):
            if texts[key] is None:
                continue
            try:
                texts[key] = check_text(texts[key], key, f'"{key.capitalize()}"')
            except DeclarationError as error:
                raise DeclarationError(f"argument '{name}': {error}") from None

        for key in ("min", "max"):
            if getattr(self, key) is not None and kind in ("bool", "str"):
                refuse(key, f"cannot be set on a {kind} parameter; remove {key}=")

        def convert(key, value):
            if _kind_of(value, kind) is None:
                refuse(key, f"must be a {_describe_type(kind)}; got {value!r}")
            return float(value) if kind == "float" else value

        default = convert("default", self.default)
        low = None if self.min is None else convert("min", self.min)
        high = None if self.max is None else convert("max", self.max)
        if low is not None and high is not None and low > high:
            refuse("min", f"({low}) is above max ({high}); swap them")
        if self.choices is not None:
            if not isinstance(self.choices, (list, tuple)) or not self.choices:
                refuse("choices", "must be a non-empty list, for example [1, 2]")
            choices = [convert("choices", c) for c in self.choices]
            if default not in choices:
                refuse("default", f"{default!r} is not one of the choices {choices}")
        else:
            choices = None
        if low is not None and default < low:
            refuse("default", f"{default} is below min ({low})")
        if high is not None and default > high:
            refuse("default", f"{default} is above max ({high})")

        spec = {"name": name, "type": kind}
        for key, value in (
            ("unit", self.unit),
            ("default", default),
            ("min", low),
            ("max", high),
            ("choices", choices),
            ("label", texts["label"]),
            ("help", texts["help"]),
        ):
            if value is not None:
                spec[key] = value
        return spec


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
    text. Then ``min``, ``max`` (both inclusive) and ``choices`` are applied.

    Example:

        >>> from nanoapp_sdk import ParameterError
        >>> from nanoapp_sdk.params import check_value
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


def check_values(specs, given: dict | None) -> dict:
    """Return every parameter's value: the given one if any, else the default.

    ``specs`` is a sequence of plain-data parameters. A name in ``given`` that no
    parameter has is refused with ``ParameterError`` naming it and listing the real names.
    The result keeps the order of ``specs``.

    Example:

        >>> from nanoapp_sdk.params import check_values
        >>> vds = {"name": "vds", "type": "float", "default": 0.1, "min": -1.0, "max": 1.0}
        >>> check_values([vds], None)
        {'vds': 0.1}
        >>> check_values([vds], {"vds": 0.5})
        {'vds': 0.5}
    """
    given = {} if given is None else given
    names = [spec["name"] for spec in specs]
    for key in given:
        if key not in names:
            raise ParameterError(
                f"unknown parameter '{key}'; the parameters are: {', '.join(names)}"
            )
    return {
        spec["name"]: (
            check_value(spec, given[spec["name"]])
            if spec["name"] in given
            else spec["default"]
        )
        for spec in specs
    }
