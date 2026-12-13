"""What a parameter's value is: read, converted, checked and resolved against `when`.

``ParamSpec.convert`` is the one conversion; ``resolve`` is the one place a `when`
is followed; ``convert_values``, ``shown_values`` and ``fill_values`` run them
over a whole list of parameters. ``parse_number`` is the one rule for typed
numbers. Standard library only; the core imports these and no private module.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import math
import re
from collections.abc import Callable, Iterable, Mapping
from typing import TYPE_CHECKING

from nanoapp_sdk.errors import ParameterError
from nanoapp_sdk.file import File, file_name_problem
from nanoapp_sdk.problem import Problem

if TYPE_CHECKING:
    from nanoapp_sdk.spec import ParamSpec

__all__ = [
    "as_number",
    "convert_values",
    "fill_values",
    "parse_number",
    "resolve",
    "sentences",
    "shown_values",
]

DEFAULT_MAX_KB = 512  # what a file may weigh unless the author says otherwise
MAX_KB = 1024  # the hard ceiling for any file


def kind_of(value, kind: str):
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


def describe_type(kind: str) -> str:
    return {
        "float": "finite number",
        "int": "whole number",
        "bool": "True or False",
        "str": "text",
    }[kind]


# --- the value of a parameter ---------------------------------------------------------

_TYPED = re.compile(r"[+-]?(?:[0-9]+(?:[.,][0-9]*)?|[.,][0-9]+)(?:[eE][+-]?[0-9]+)?")
_WHOLE = re.compile(r"[+-]?[0-9]+")


def parse_number(text: str) -> float | None:
    """The number `text` holds, or None when it is not one (or not text).

    The one rule for a typed number, the live bench's and the experiments': an optional
    sign, ASCII digits with at most one decimal separator ("." or ","; a comma is never a
    thousands separator, so "1,000" is 1.0), an optional exponent, surrounding spaces
    allowed; nothing else ("1_0", "1 000", "1,0,0", other scripts' digits, "inf", "nan"
    and anything that does not fit a float are refused).

    >>> parse_number(" 1,5e3 "), parse_number("1 000"), parse_number("nan")
    (1500.0, None, None)
    """
    if not isinstance(text, str):
        return None
    cleaned = text.strip()
    if not _TYPED.fullmatch(cleaned):
        return None
    try:
        value = float(cleaned.replace(",", "."))
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    return value + 0.0  # -0 becomes 0


def as_number(kind: str, value: object, form: bool) -> tuple[object, Problem | None]:
    """`(number, problem)`: `value` as an int or a float (`kind`), bounds not applied.
    `form` as in `ParamSpec.convert`."""
    if isinstance(value, str):
        if not form:
            return None, Problem("wrong-type", {"type": kind})
        text = value.strip()
        if not text:
            return None, Problem("empty")
        number = parse_number(text)
        if number is None:
            return None, Problem("not-a-number")
        if kind == "int":
            if not _WHOLE.fullmatch(text):
                return None, Problem("not-an-integer")
            return int(text), None
        return number, None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None, Problem("wrong-type", {"type": kind})
    if isinstance(value, float) and not math.isfinite(value):
        return None, Problem("not-a-number")
    if kind == "int":
        if isinstance(value, float):
            if not form:
                return None, Problem("wrong-type", {"type": kind})
            if value != int(value):
                return None, Problem("not-an-integer")
        return int(value), None
    try:
        return float(value), None
    except OverflowError:  # an int too large for a float
        return None, Problem("not-a-number")


def convert(
    spec: ParamSpec, value: object, form: bool
) -> tuple[object, Problem | None]:
    """`(converted, problem)`: the value a parameter takes, or what is wrong with `value`.

    Exactly one of them is None. A float comes back as a float, a file as a `File`.
    `form=True` is what a form or the command line gives: number text is read by
    `parse_number`, a whole float stands for an int; otherwise a value must already
    have the type (an int is no float's text, a float no int). Problems: `empty`,
    `not-a-number`, `not-an-integer`, `below-min` (`min`, `unit`), `above-max` (`max`,
    `unit`), `not-a-choice` (`choices`), `wrong-type` (`type`), and for a file
    `missing-file`, `bad-file-name` (`name`), `wrong-suffix` (`suffixes`), `too-large`
    (`max_kb`) and `changed` (the sha256 no longer matches the data).
    """
    if spec.type == "file":
        return _file(spec, value)
    if value is None and spec.optional:
        return None, None
    if spec.type in ("int", "float"):
        value, problem = as_number(spec.type, value, form)
        if problem is not None:
            return None, problem
        unit = spec.unit or ""
        if spec.min is not None and value < spec.min:
            return None, Problem("below-min", {"min": spec.min, "unit": unit})
        if spec.max is not None and value > spec.max:
            return None, Problem("above-max", {"max": spec.max, "unit": unit})
    elif spec.type == "bool":
        if not isinstance(value, bool):
            return None, Problem("wrong-type", {"type": spec.type})
    elif not isinstance(value, str):
        return None, Problem("wrong-type", {"type": spec.type})
    if spec.choices is not None and value not in spec.choices:
        return None, Problem("not-a-choice", {"choices": list(spec.choices)})
    return value, None


def _file(spec: ParamSpec, value: object) -> tuple[object, Problem | None]:
    """A `File`, or a dict `{"name", "data", "sha256"?}` (data bytes or base64 text;
    a `path` may come with it and is ignored), as a `File`."""
    if value is None:
        return None, Problem("missing-file")
    limit = min(spec.max_kb or DEFAULT_MAX_KB, MAX_KB)
    sha = None
    if isinstance(value, Mapping):
        data = value.get("data")
        if isinstance(data, str):
            if len(data) * 3 // 4 > limit * 1024 + 2:  # too big to be worth decoding
                return None, Problem("too-large", {"max_kb": limit})
            try:
                data = base64.b64decode(data, validate=True)
            except (binascii.Error, ValueError):
                return None, Problem("wrong-type", {"type": "file"})
        if not isinstance(value.get("name"), str) or not isinstance(
            data, (bytes, bytearray)
        ):
            return None, Problem("wrong-type", {"type": "file"})
        sha = value.get("sha256")
        name, data = value["name"], bytes(data)
    elif isinstance(value, File):
        name, data = value.name, value.data
    else:
        return None, Problem("wrong-type", {"type": "file"})
    if file_name_problem(name) is not None:
        return None, Problem("bad-file-name", {"name": name})
    suffixes = tuple(spec.suffixes or ())
    if suffixes and not name.lower().endswith(tuple(s.lower() for s in suffixes)):
        return None, Problem("wrong-suffix", {"suffixes": list(suffixes)})
    if len(data) > limit * 1024:
        return None, Problem("too-large", {"max_kb": limit})
    digest = hashlib.sha256(data).hexdigest()
    if sha is not None and (not isinstance(sha, str) or sha.lower() != digest):
        return None, Problem("changed")
    return File(name, data), None


def sentence(spec: ParamSpec, value: object, problem: Problem) -> str:
    """The sentence a `ParameterError` carries for `problem` found in `value`."""
    name, facts = spec.name, problem.facts
    who = f"parameter '{name}'"
    code = problem.code
    if code == "missing-file":
        return f"{who} needs a file"
    if code == "bad-file-name":
        return f"{who}: file name {facts['name']!r} {file_name_problem(facts['name'])}"
    if code == "wrong-suffix":
        name_given = value.name if isinstance(value, File) else value["name"]
        return (
            f"{who} must be a {' or '.join(facts['suffixes'])} file; got {name_given}"
        )
    if code == "too-large":
        return str(_too_big(name, _size_of(value), facts["max_kb"]))
    if code == "changed":
        sha = value.get("sha256")
        if not isinstance(sha, str):
            return f"{who}: the sha256 must be 64 hex digits (text); got {sha!r}"
        return f"{who}: the sha256 of {value.get('name')} does not match its data"
    if code == "below-min" or code == "above-max":
        if spec.min is not None and spec.max is not None:
            return f"{who} must be between {spec.min} and {spec.max}; got {value!r}"
        if code == "below-min":
            return f"{who} must be at least {spec.min}; got {value!r}"
        return f"{who} must be at most {spec.max}; got {value!r}"
    if code == "not-a-choice":
        allowed = ", ".join(str(c) for c in spec.choices)
        return f"{who} must be one of: {allowed}; got {value!r}"
    if spec.type == "file":
        return f"{who} must be a file; got {value!r}"
    return f"{who} must be a {describe_type(spec.type)}; got {value!r}"


def _size_of(value: object) -> int:
    """The bytes a file value holds (what a base64 text will decode to, near enough)."""
    if isinstance(value, File):
        return value.size
    data = value.get("data")
    if isinstance(data, str):
        return len(data) * 3 // 4 - min(len(data) - len(data.rstrip("=")), 2)
    return len(data)


def _too_big(name: str, size: int, max_kb: int) -> ParameterError:
    """The refusal for a file of `size` bytes above `max_kb` (1 kB is 1024 bytes).

    Sizes are read in kB or MB; a rounded size would read like the limit, so both are
    also given in bytes.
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


def _matches(value, values) -> bool:
    """True when `value` is one of `values`, type included.

    A bool, a number and a text never match one another (`True` is not `1`, `"1"` is
    not `1`); an int matches an equal float.
    """

    def family(item):
        return (
            "bool"
            if isinstance(item, bool)
            else ("text" if isinstance(item, str) else "number")
        )

    return any(family(item) == family(value) and item == value for item in values)


def resolve(specs: Iterable[ParamSpec], value_of: Callable) -> dict:
    """`{name: (value, problem)}` for the parameters shown, in `specs` order.

    The one place a `when` is followed, for the SDK, the core and the CLI. A parameter is
    asked (`value_of(spec) -> (value, problem)`) only after the field its `when` names,
    and only when that field is shown with one of the listed values; one that stays
    hidden is left out. `value` is what other fields' `when` compare against (a bad value
    counts as its default), `problem` is what `value_of` reports about it. A `when` that
    loops or names nothing hides its field (declarations refuse both).

    >>> from nanoapp_sdk.spec import ParamSpec, When
    >>> use = ParamSpec("use", "str", default="fixed")
    >>> value = ParamSpec("value", "float", default=1.0, when=When("use", ("fixed",)))
    >>> list(resolve([use, value], lambda spec: (spec.default, None)))
    ['use', 'value']
    >>> list(resolve([use, value], lambda spec: ("inner", None)))
    ['use']
    """
    specs = list(specs)
    by_name = {spec.name: spec for spec in specs}
    found: dict = {}

    def visit(spec):
        if spec.name in found:
            return found[spec.name]
        found[spec.name] = None  # a loop shows nothing
        when = spec.when
        if when is not None:
            other = by_name.get(when.name)
            seen = visit(other) if other is not None else None
            if seen is None or not _matches(seen[0], when.values):
                return None
        found[spec.name] = value_of(spec)
        return found[spec.name]

    for spec in specs:
        visit(spec)
    return {
        spec.name: found[spec.name] for spec in specs if found[spec.name] is not None
    }


def _walk(
    specs: list[ParamSpec], values: Mapping[str, object], form: bool
) -> dict[str, tuple[object, Problem | None]]:
    """`{name: (value, problem)}` of the shown parameters: the value a missing one takes
    is its default, a bad one counts as its default for the `when`s that read it."""

    def take(spec: ParamSpec) -> tuple[object, Problem | None]:
        if spec.name in values:
            value, problem = spec.convert(values[spec.name], form=form)
        elif spec.type == "file":  # a file has no default: one must be chosen
            value, problem = None, Problem("missing-file")
        else:
            value, problem = spec.default, None
        return (value if problem is None else spec.default), problem

    return resolve(specs, take)


def convert_values(
    params: Iterable[ParamSpec], values: Mapping[str, object], *, form: bool = True
) -> tuple[dict[str, object], dict[str, Problem]]:
    """`(converted, problems)`: the values the shown parameters take, and what is wrong.

    `converted` holds each shown parameter without a problem (a missing one takes its
    default); `problems` is `name -> Problem`, `{}` when all is good. A parameter whose
    `when` does not hold is left out: not checked, not required, its value ignored.
    A name no parameter has is a problem, `unknown-parameter`; a file with no value,
    `missing-file`. `form` as in `ParamSpec.convert`.

    >>> from nanoapp_sdk.spec import ParamSpec
    >>> n = ParamSpec("n", "int", default=1, min=0)
    >>> convert_values([n], {"n": "-1"})[1]["n"].code
    'below-min'
    >>> convert_values([n], {})
    ({'n': 1}, {})
    """
    specs = list(params)
    names = {spec.name for spec in specs}
    problems: dict[str, Problem] = {
        str(key): Problem("unknown-parameter") for key in values if key not in names
    }
    converted: dict[str, object] = {}
    for name, (value, problem) in _walk(specs, values, form).items():
        if problem is None:
            converted[name] = value
        else:
            problems[name] = problem
    return converted, problems


def shown_values(
    params: Iterable[ParamSpec], values: Mapping[str, object], *, form: bool = True
) -> dict[str, object]:
    """`{name: value}` of every shown parameter, a bad value counting as the default.

    What `convert_values` leaves out when a value is bad is here too: this says which
    fields the form shows, `convert_values` which are right.

    >>> from nanoapp_sdk.spec import ParamSpec
    >>> n = ParamSpec("n", "int", default=1, min=0)
    >>> shown_values([n], {"n": -1})
    {'n': 1}
    """
    return {
        name: value for name, (value, _) in _walk(list(params), values, form).items()
    }


def fill_values(
    params: Iterable[ParamSpec], given: Mapping[str, object] | None
) -> dict:
    """The value of every shown parameter: the one given, or the default.

    A value of the wrong type or outside its bounds is refused with `ParameterError`
    naming the parameter; so is an unknown name (listing the real ones) and a file
    with no value. The result keeps the order of `params`. A parameter whose `when` is
    false is left out. The type must already be right (`form=False`).

    >>> from nanoapp_sdk.spec import ParamSpec
    >>> vds = ParamSpec("vds", "float", default=0.1, min=-1.0, max=1.0)
    >>> fill_values([vds], None), fill_values([vds], {"vds": 1})
    ({'vds': 0.1}, {'vds': 1.0})
    """
    given = {} if given is None else dict(given)
    specs = list(params)
    names = [spec.name for spec in specs]
    for spec in specs:
        if spec.when is not None and spec.when.name not in names:
            raise ParameterError(
                f"parameter '{spec.name}' shows only when '{spec.when.name}' has a value, "
                f"but there is no such parameter; the parameters are: {', '.join(names)}"
            )
    values, problems = convert_values(specs, given, form=False)
    for name, message in sentences(specs, given, problems):
        raise ParameterError(message)
    return values


def sentences(
    params: Iterable[ParamSpec],
    given: Mapping[str, object],
    problems: Mapping[str, Problem],
) -> list[tuple[str, str]]:
    """`[(name, sentence)]` for each problem `convert_values` found in `given`, in order.

    The text a `ParameterError` carries, for the command line and the dev-mode form; the
    app turns a `Problem` into a sentence of its own.
    """
    by_name = {spec.name: spec for spec in params}
    return [
        (
            name,
            f"unknown parameter '{name}'; the parameters are: {', '.join(by_name)}"
            if name not in by_name
            else sentence(by_name[name], given.get(name), problem),
        )
        for name, problem in problems.items()
    ]
