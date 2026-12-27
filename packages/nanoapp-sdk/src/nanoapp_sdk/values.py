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

LIST_OF = {"list[str]": "str", "list[int]": "int", "list[float]": "float"}
DEFAULT_MAX_KB = 512  # what a file may weigh unless the author says otherwise
MAX_KB = 10_240  # the hard ceiling for any file


def finite_number(value) -> bool:
    """Whether ``value`` is a finite int or float, not a bool. An int too large for a
    float raises ``OverflowError``."""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def kind_of(value, kind: str):
    """``kind`` if ``value`` is acceptable for that type (floats must be finite), else None."""
    if kind == "bool":
        ok = isinstance(value, bool)
    elif kind == "int":
        ok = isinstance(value, int) and not isinstance(value, bool)
    elif kind == "float":
        try:
            ok = finite_number(value)
        except OverflowError:  # an int too large for a float
            ok = False
    else:
        ok = isinstance(value, str)
    return kind if ok else None


def describe_type(kind: str) -> str:
    if kind in LIST_OF:
        return f"list of {describe_type(LIST_OF[kind])}s"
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

    The one rule for a typed number: an optional sign, ASCII digits with at most one
    decimal separator ("." or ","; a comma is never a thousands separator, so "1,000" is
    1.0), an optional exponent, spaces around. Nothing else ("1_0", "1 000", "inf", "nan").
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
    `parse_number`, a whole float stands for an int, blank text in an optional number
    is None (the command line refuses it before); otherwise a value must already
    have the type (an int is no float's text, a float no int). Problems: `empty`,
    `not-a-number`, `not-an-integer`, `below-min` (`min`, `unit`), `above-max` (`max`,
    `unit`), `not-a-choice` (`choices`), `wrong-type` (`type`), and for a file
    `missing-file`, `bad-file-name` (`name`), `wrong-suffix` (`suffixes`), `too-large`
    (`max_kb`) and `changed` (the sha256 no longer matches the data).
    """
    if spec.type == "file":
        return _file(spec, value)
    left_empty = form and spec.type in ("int", "float") and isinstance(value, str)
    if spec.optional and (value is None or (left_empty and not value.strip())):
        return None, None
    if spec.type in LIST_OF:
        return _multi(spec, value)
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


def _multi(spec: ParamSpec, value: object) -> tuple[object, Problem | None]:
    """A multi-select's value: the ticked options, in `choices` order, or the problem."""
    kind = LIST_OF[spec.type]
    if not isinstance(value, (list, tuple)) or any(
        kind_of(item, kind) is None for item in value
    ):
        return None, Problem("wrong-type", {"type": spec.type})
    ticked = [float(item) if kind == "float" else item for item in value]
    if any(item not in spec.choices for item in ticked):
        return None, Problem("not-a-choice", {"choices": list(spec.choices)})
    chosen = [choice for choice in spec.choices if choice in ticked]
    if spec.min is not None and len(chosen) < spec.min:
        return None, Problem("too-few", {"min": spec.min})
    if spec.max is not None and len(chosen) > spec.max:
        return None, Problem("too-many", {"max": spec.max})
    return chosen, None


def file_limit_kb(spec: ParamSpec) -> int:
    """The most a file parameter's file may weigh, in KB: its `max_kb`, else the default, never
    above the ceiling."""
    return min(spec.max_kb or DEFAULT_MAX_KB, MAX_KB)


def _file(spec: ParamSpec, value: object) -> tuple[object, Problem | None]:
    """A `File`, or a dict `{"name", "data", "sha256"?}` (data bytes or base64 text;
    a `path` may come with it and is ignored), as a `File`."""
    if value is None:
        return None, Problem("missing-file", {"label": spec.label or spec.name})
    limit = file_limit_kb(spec)
    sha = None
    if isinstance(value, Mapping):
        data = value.get("data")
        if isinstance(data, str):
            if len(data) * 3 // 4 > limit * 1024 + 2:  # too big to be worth decoding
                return None, _too_large(value.get("name"), _size_of(value), limit)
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
        return None, _too_large(name, len(data), limit)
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
        return f"Choose a file for \u201c{file_label(spec)}\u201d"
    if code == "bad-file-name":
        return f"{who}: file name {facts['name']!r} {file_name_problem(facts['name'])}"
    if code == "wrong-suffix":
        name_given = value.name if isinstance(value, File) else value["name"]
        return (
            f"{who} must be a {' or '.join(facts['suffixes'])} file; got {name_given}"
        )
    if code == "too-large":
        return (
            f"{facts['name']} is {size_text(facts['size'], True)}, "
            f"over the {size_text(facts['max_kb'] * 1024, False)} limit"
        )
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
    if code == "too-few":
        return f"{who} needs at least {spec.min} ticked; got {value!r}"
    if code == "too-many":
        return f"{who} needs at most {spec.max} ticked; got {value!r}"
    if code == "not-a-choice":
        allowed = ", ".join(str(c) for c in spec.choices)
        return f"{who} must be one of: {allowed}; got {value!r}"
    if spec.type == "file":
        return f"{who} must be a file; got {value!r}"
    return f"{who} must be a {describe_type(spec.type)}; got {value!r}"


def _too_large(name: object, size: int, limit: int) -> Problem:
    """The `too-large` problem for a file of `size` bytes against `limit` kB."""
    return Problem("too-large", {"name": str(name), "size": size, "max_kb": limit})


def _size_of(value: object) -> int:
    """The bytes a file value holds (what a base64 text will decode to, near enough)."""
    if isinstance(value, File):
        return value.size
    data = value.get("data")
    if isinstance(data, str):
        return len(data) * 3 // 4 - min(len(data) - len(data.rstrip("=")), 2)
    return len(data)


def size_text(size: float, up: bool) -> str:
    """A size in bytes as whole kB below 1 MB, else whole MB: rounded up for a file's size, down for a
    limit. A size that rounds up to 1024 kB reads "1 MB". The one place the words get sizes."""
    mb = 1024 * 1024
    if size < mb:
        kb = math.ceil(size / 1024) if up else math.floor(size / 1024)
        if kb < 1024:
            return f"{kb} kB"
    return f"{math.ceil(size / mb) if up else math.floor(size / mb)} MB"


def file_label(spec: ParamSpec, language: str = "en") -> str:
    """A file parameter's shown name in `language` (English where it has none), else its name."""
    label = spec.label
    if isinstance(label, Mapping):
        label = label.get(language) or label.get("en") or next(iter(label.values()), "")
    return str(label or spec.name)


def _matches(value, values) -> bool:
    """True when `value` is one of `values`, type included.

    A bool, a number and a text never match one another (`True` is not `1`, `"1"` is
    not `1`); an int matches an equal float. A list (a multi-select) matches when
    any option ticked does.
    """
    if isinstance(value, list):
        return any(_matches(item, values) for item in value)

    def family(item):
        return (
            "bool"
            if isinstance(item, bool)
            else ("text" if isinstance(item, str) else "number")
        )

    return any(family(item) == family(value) and item == value for item in values)


def resolve(specs: Iterable[ParamSpec], value_of: Callable) -> dict:
    """`{name: (value, problem)}` of the parameters shown, in `specs` order.

    The one place a `when` is followed. `value_of(spec) -> (value, problem)` is asked
    only for a parameter whose `when` names a field shown with one of its values; a
    hidden one is left out. A bad value counts as its default for the `when`s that read
    it. A `when` that loops or names nothing hides its field (declarations refuse both).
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
            value, problem = (
                None,
                Problem("missing-file", {"label": spec.label or spec.name}),
            )
        else:
            value, problem = spec.default, None
        return (value if problem is None else spec.default), problem

    return resolve(specs, take)


def convert_values(
    params: Iterable[ParamSpec], values: Mapping[str, object], *, form: bool = True
) -> tuple[dict[str, object], dict[str, Problem]]:
    """`(converted, problems)`: what each shown parameter takes, and what is wrong.

    `converted` holds each shown parameter without a problem (a missing one takes its
    default); `problems` is `name -> Problem`. A parameter whose `when` does not hold is
    left out, not checked. A name no parameter has is `unknown-parameter`, a file with
    no value `missing-file`. `form` as in `ParamSpec.convert`.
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

    The same fields `convert_values` keeps, whatever is wrong with them.
    """
    return {
        name: value for name, (value, _) in _walk(list(params), values, form).items()
    }


def fill_values(
    params: Iterable[ParamSpec], given: Mapping[str, object] | None
) -> dict:
    """The value of every shown parameter: the one given, or the default.

    A wrong value, an unknown name (listing the real ones) or a file with no value is
    refused with a `ParameterError` naming the parameter. The type must already be
    right (`form=False`); the result keeps the order of `params`.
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
