"""The catalog of problems: a `Problem`'s code and facts, said in each language.

`problems.toml` holds, per code, one sentence for each language in `LANGUAGES` with the
facts as `{name}` placeholders (`str.format` rules). Two things go beyond that:

- `{names:list}` says a list of names ("a, b and c"; "a, b e c").
- `by = "fact"` makes the entry's sentences a table, one per variant of that fact: its text
  when it is a non-empty text, `none` when it is absent, None, empty or an empty list, `some`
  for any other value; a variant with no sentence of its own takes `other`. `by = "a,b"`
  joins two facts' variants with `+` (`"analysis+some"`).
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

_CATALOG: dict[str, dict[str, Any]] = tomllib.loads(
    Path(__file__).with_name("problems.toml").read_text(encoding="utf-8")
)
CODES: frozenset[str] = frozenset(_CATALOG)


def _variant(value: object) -> str:
    """Which of an entry's variant sentences a fact picks (see the module docstring)."""
    if value is None or value in ("", [], ()):
        return "none"
    return value if isinstance(value, str) else "some"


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
        return _own_words(kwargs[key], self._language)

    def format_field(self, value, format_spec):
        if format_spec == "list":
            names = [str(value)] if isinstance(value, str) else [str(i) for i in value]
            if len(names) < 2:
                return "".join(names)
            return f"{', '.join(names[:-1])} {_AND[self._language]} {names[-1]}"
        if format_spec == "lines":
            return " / ".join(str(line) for line in value)
        return super().format_field(value, format_spec)


def _template(entry: Mapping[str, Any], language: str, facts: Mapping[str, Any]) -> str:
    text = entry[language]
    if isinstance(text, str):
        return text
    key = "+".join(_variant(facts.get(name)) for name in entry["by"].split(","))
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
