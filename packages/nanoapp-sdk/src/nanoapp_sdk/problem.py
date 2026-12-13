"""One shape for "something is in the way": a stable code and the named facts it is about.

The app turns a problem into a sentence in the user's language from its catalog
(``nanoapp_core/problems.toml``); the code and the facts are what travel, never the sentence.
Standard library only.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any


@dataclass(frozen=True)
class Problem:
    """A problem: `code` (stable, kebab-case) and `facts` (named, JSON-able values such as
    ``role``, ``channel``, ``instrument``, ``value``, ``unit``, ``have``, ``min``).

    `facts` is kept as a read-only copy, so the problem cannot change after it is made. Two
    problems are equal when their codes and facts are.

    >>> from nanoapp_sdk.problem import Problem
    >>> Problem("missing-role", {"role": "gate", "kind": "source meter"}).to_json()
    {'code': 'missing-role', 'facts': {'role': 'gate', 'kind': 'source meter'}}
    """

    code: str
    facts: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "facts", MappingProxyType(dict(self.facts)))

    def to_json(self) -> dict:
        return {"code": self.code, "facts": dict(self.facts)}

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> Problem:
        """The problem `to_json` made; ValueError when `data` is not that shape."""
        if (
            not isinstance(data, Mapping)
            or not isinstance(data.get("code"), str)
            or not isinstance(data.get("facts", {}), Mapping)
        ):
            raise ValueError(f"not a problem: {data!r}")
        return cls(data["code"], data.get("facts", {}))

    def __reduce__(self):  # a read-only mapping does not copy or pickle by itself
        return (type(self), (self.code, dict(self.facts)))

    def __hash__(self) -> int:
        return hash(self.code)
