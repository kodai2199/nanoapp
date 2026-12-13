"""The catalog of problems: a `Problem`'s code and facts, said in each language.

`problems.toml` holds, per code, one sentence for each language in `LANGUAGES` with the
facts as `{name}` placeholders (`str.format` rules). Two things go beyond that:

- `{names:list}` says a list of names ("a, b and c"; "a, b e c").
- `by = "fact"` makes the entry's sentences a table, one per variant of that fact: `none`
  when it is absent, None, empty or an empty list; its own text when that is a key of the
  table (`by = "reason"`); `one` for a list of one item, when the table has that key; `some` for any other value; a variant with no sentence of its own takes `other`. `by = "a,b"`
  joins two facts' variants with `+` (`"analysis+some"`).
- `{names:or}` says a list with "or" between ("a or b"; "a o b").
- `{names:quoted}` says a list with each name in “ ”, `{names:commas}` says it with a comma
  between.
- `{lines:lines}` says a list of lines on one line, with " / " between them.

A fact that is the plugin author's own words (`{"en": ..., "it": ...}`) is said in the
sentence's language. The core never says a sentence in the window: the window asks `words`.
"""

from __future__ import annotations

import string
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from nanoapp_sdk.problem import Problem

__all__ = ["CODES", "LANGUAGES", "reason_text", "sentence", "words"]

LANGUAGES = ("en", "it")
_AND = {"en": "and", "it": "e"}
_OR = {"en": "or", "it": "o"}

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


class _Said(string.Formatter):
    def __init__(self, language: str) -> None:
        self._language = language

    def get_value(self, key, args, kwargs):
        return _own_words(kwargs.get(key), self._language)

    def format_field(self, value, format_spec):
        if value is None:  # a fact that is missing or None: a mark, never a crash
            return "?"
        if format_spec == "list":
            names = [str(value)] if isinstance(value, str) else [str(i) for i in value]
            if len(names) < 2:
                return "".join(names)
            return f"{', '.join(names[:-1])} {_AND[self._language]} {names[-1]}"
        if format_spec == "or":
            names = [str(value)] if isinstance(value, str) else [str(i) for i in value]
            return f" {_OR[self._language]} ".join(names)
        if format_spec == "quoted":
            return ", ".join(f"“{one}”" for one in value)
        if format_spec == "commas":
            return ", ".join(str(one) for one in value)
        if format_spec == "lines":
            return " / ".join(str(line) for line in value)
        return super().format_field(value, format_spec)


def _template(entry: Mapping[str, Any], language: str, facts: Mapping[str, Any]) -> str:
    text = entry[language]
    if isinstance(text, str):
        return text
    names = entry["by"].split(",")
    parts = {part for key in text for part in key.split("+")}
    key = "+".join(_variant(facts.get(name), parts) for name in names)
    return text[key] if key in text else text["other"]


def words(problem: Problem) -> dict[str, str]:
    """The problem said in every language, its facts filled in. KeyError for a code the
    catalog lacks."""
    entry = _CATALOG[problem.code]
    return {
        language: _Said(language).vformat(
            _template(entry, language, problem.facts), (), dict(problem.facts)
        )
        for language in LANGUAGES
    }


def sentence(problem: Problem) -> str:
    """The English sentence, for the command line and the logs."""
    return words(problem)["en"]


def reason_text(reason: Problem | str) -> str:
    """The sentence of a reason that is a problem, or the text it already is: why a run ended
    badly may be the experiment's own words, which have no code."""
    return sentence(reason) if isinstance(reason, Problem) else reason
