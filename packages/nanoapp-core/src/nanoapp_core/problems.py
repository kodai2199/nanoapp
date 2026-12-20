"""The catalog of problems: a `Problem`'s code and facts, said in each language.

`problems.toml` holds, per code, one sentence for each language in `LANGUAGES` with the
facts as `{name}` placeholders (`str.format` rules). Two things go beyond that:

- `by = "fact"` makes the entry's sentences a table, one per variant of that fact: `none`
  when it is absent, None, empty or an empty list; its own text when that is a key of the
  table (`by = "reason"`); `one` for a list of one item, when the table has that key; `some` for any other value; a variant with no sentence of its own takes `other`. `by = "a,b"`
  joins two facts' variants with `+` (`"analysis+some"`). A key may name
  only the first facts (`"build-failed"` for any `detail` that has no key of its own).
- `{names:or}` says a list with "or" between ("a or b"; "a o b").
- `{channels:channels}` says channels ("smu1:a" as "smu1 · a") with a comma between.
- `{names:quoted}` says a list with each name in “ ”, `{names:commas}` says it with a comma
  between ("none" for an empty one).
- `{kind:kind}` says an entry's kind ("experiment" as "esperimento").
- `{value:short}` says a number in the fewest digits (25.0 as “25”).
- `{size:bytes}` says a size in bytes as whole MB, or whole kB below 1 MB, rounded up (so a file
  over a limit never reads like it); `{max_kb:kb}` says a size in kB so, rounded down.
- `{choices:shorts}` says a list of numbers so, with a comma between.
- `{lines:lines}` says a list of lines on one line, stripped, with " / " between them.
- `{lines:joined}` says a list of lines (each text, or the author's own words in each language) on
  one line, stripped, "; " between them.
- `{detail:tool}` says what a build tool wrote as one line (see `_tool_lines`).
- `{system:system}` says a system's code as its name ("windows" as "Windows"), `{systems:systems}`
  a list of them, "no system" for none.

An entry may also have `short_en` and `short_it`, shaped like `en` and `it`: the problem in a few
words, for a card with two lines. `short` falls back to the whole sentence.

A fact that is the plugin author's own words (`{"en": ..., "it": ...}`) is said in the
sentence's language. The core never says a sentence in the window: the window asks `words`.
"""

from __future__ import annotations

import math
import string
import tomllib
from decimal import Decimal
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from nanoapp_sdk.problem import Problem

__all__ = ["CODES", "LANGUAGES", "Problem", "reason_text", "sentence", "short", "words"]

LANGUAGES = ("en", "it")
_NONE = {"en": "none", "it": "nessuno"}
_OR = {"en": "or", "it": "o"}
_KINDS = {
    "en": {"driver": "driver", "analysis": "analysis", "experiment": "experiment"},
    "it": {"driver": "driver", "analysis": "analisi", "experiment": "esperimento"},
}
_SYSTEMS = {"windows": "Windows", "macos": "macOS", "linux": "Linux"}
_NO_SYSTEM = {"en": "no system", "it": "nessun sistema"}

_CATALOG: dict[str, dict[str, Any]] = tomllib.loads(
    Path(__file__).with_name("problems.toml").read_text(encoding="utf-8")
)
CODES: frozenset[str] = frozenset(_CATALOG)


def _variant(value: object, options: Mapping[str, str] = {}) -> str:
    """Which of an entry's variant sentences a fact picks (see the module docstring)."""
    if value is None or value in ("", [], ()):
        return "none"
    if isinstance(value, list) and len(value) == 1 and "one" in options:
        return "one"
    return value if isinstance(value, str) and value in options else "some"


def _own_words(value: object, language: str) -> object:
    """An author's `{en, it}` map as its text in `language` (English when it lacks it), and a
    problem inside a fact (`Problem.to_json()`) as its own sentence."""
    if isinstance(value, Mapping) and "code" in value:
        return words(Problem.from_json(value))[language]
    if isinstance(value, Mapping) and value and set(value) <= set(LANGUAGES):
        return value.get(language) or value.get("en") or next(iter(value.values()))
    return value


def _short_number(value: object) -> str:
    """The shortest text that gives the number back, with no exponent: 25.0 as "25", 0.5 as
    "0.5"."""
    text = format(Decimal(repr(float(value))), "f")  # type: ignore[arg-type]
    return text[:-2] if text.endswith(".0") else text


def _size_text(size: object, down: bool, factor: int) -> str:
    """A size in bytes (`factor` bytes per unit given) in whole MB, or whole kB below 1 MB; rounded
    up for a file's size, down for a limit. "?" for what is no number."""
    try:
        size = float(size) * factor  # type: ignore[arg-type]
    except TypeError, ValueError:
        return "?"
    unit, divisor = ("MB", 1024 * 1024) if size >= 1024 * 1024 else ("kB", 1024)
    whole = size / divisor
    return f"{math.floor(whole) if down else math.ceil(whole)} {unit}"


class _Said(string.Formatter):
    def __init__(self, language: str) -> None:
        self._language = language

    def get_value(self, key, args, kwargs):
        return _own_words(kwargs.get(key), self._language)

    def format_field(self, value, format_spec):
        if value is None:  # a fact that is missing or None: a mark, never a crash
            return "?"
        if format_spec == "or":
            names = [str(value)] if isinstance(value, str) else [str(i) for i in value]
            return f" {_OR[self._language]} ".join(names)
        if format_spec == "quoted":
            return ", ".join(f"“{one}”" for one in value)
        if format_spec == "channels":
            return ", ".join(str(one).replace(":", " · ") for one in value)
        if format_spec == "commas":
            if not value:
                return _NONE[self._language]
            names = [value] if isinstance(value, str) else value
            return ", ".join(str(one) for one in names)
        if format_spec == "kind":
            return _KINDS[self._language].get(str(value), str(value))
        if format_spec == "system":
            return _SYSTEMS.get(str(value), str(value))
        if format_spec == "systems":
            if not value:
                return _NO_SYSTEM[self._language]
            return ", ".join(_SYSTEMS.get(str(one), str(one)) for one in value)
        if format_spec == "short":
            return _short_number(value)
        if format_spec in ("bytes", "kb"):
            return _size_text(
                value, format_spec == "kb", 1024 if format_spec == "kb" else 1
            )
        if format_spec == "shorts":
            return ", ".join(_short_number(one) for one in value)
        if format_spec == "lines":
            return " / ".join(
                line for line in (str(one).strip() for one in value) if line
            )
        if format_spec == "joined":
            return "; ".join(
                line
                for line in (
                    str(_own_words(one, self._language)).strip() for one in value
                )
                if line
            )
        if format_spec == "tool":
            return _tool_lines(str(value))
        return super().format_field(value, format_spec)


def _tool_lines(said: str) -> str:
    """What a build tool said as one line: stripped, empty lines dropped, joined with a slash. uv's
    progress lines before its first "error" are left out: they say nothing about what went wrong."""
    lines = [line.strip() for line in said.splitlines() if line.strip()]
    first = next((i for i, line in enumerate(lines) if line.startswith("error")), 0)
    return " / ".join(lines[first:])


def _template(entry: Mapping[str, Any], key: str, facts: Mapping[str, Any]) -> str:
    text = entry[key]
    if isinstance(text, str):
        return text
    names = entry["by"].split(",")
    parts = {part for key in text for part in key.split("+")}
    picked = [_variant(facts.get(name), parts) for name in names]
    for length in range(len(picked), 0, -1):  # a key may name only the first facts
        if "+".join(picked[:length]) in text:
            return text["+".join(picked[:length])]
    return text["other"]


def _said(problem: Problem, prefix: str) -> dict[str, str]:
    entry = _CATALOG[problem.code]
    return {
        language: _Said(language).vformat(
            _template(entry, prefix + language, problem.facts), (), dict(problem.facts)
        )
        for language in LANGUAGES
    }


def words(problem: Problem) -> dict[str, str]:
    """The problem said in every language, its facts filled in. KeyError for a code the
    catalog lacks."""
    return _said(problem, "")


def short(problem: Problem) -> dict[str, str]:
    """The problem in a few words in every language: its `short_` sentence, else `words`."""
    if "short_en" not in _CATALOG[problem.code]:
        return words(problem)
    return _said(problem, "short_")


def sentence(problem: Problem) -> str:
    """The English sentence, for the command line and the logs."""
    return words(problem)["en"]


def reason_text(reason: Problem | str) -> str:
    """The sentence of a reason that is a problem, or the text it already is: why a run ended
    badly may be the experiment's own words, which have no code."""
    return sentence(reason) if isinstance(reason, Problem) else reason
