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


def _refuse(self, *args, **kwargs):
    raise TypeError("the facts of a problem cannot be changed")


class _FrozenMap(dict):
    """A dict nobody can change: still a dict, so it is JSON-able and equal to the plain one."""

    __setitem__ = __delitem__ = clear = pop = popitem = setdefault = update = _refuse
    __ior__ = _refuse


class _FrozenList(list):
    """A list nobody can change: still a list, so it is JSON-able and equal to the plain one."""

    __setitem__ = __delitem__ = __iadd__ = __imul__ = _refuse
    append = clear = extend = insert = pop = remove = reverse = sort = _refuse


def _frozen(value: Any) -> Any:
    """`value` with its maps and lists copied and frozen, all the way down (a tuple becomes a
    frozen list: facts are JSON-able)."""
    if isinstance(value, Mapping):
        return _FrozenMap({key: _frozen(one) for key, one in value.items()})
    if isinstance(value, (list, tuple)):
        return _FrozenList(_frozen(one) for one in value)
    return value


def _plain(value: Any) -> Any:
    """What `_frozen` made, as plain maps and lists again."""
    if isinstance(value, Mapping):
        return {key: _plain(one) for key, one in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(one) for one in value]
    return value


@dataclass(frozen=True)
class Problem:
    """A problem: `code` (stable, kebab-case) and `facts` (named, JSON-able values such as
    ``role``, ``channel``, ``instrument``, ``value``, ``unit``, ``have``, ``min``).

    `facts` is kept as a frozen copy all the way down (lists and maps inside a fact too, still
    equal to the plain ones), so neither the caller nor a reader can change the problem after
    it is made; `to_json` gives plain lists and maps back. Two problems are equal when their
    codes and facts are.

    >>> from nanoapp_sdk.problem import Problem
    >>> Problem("missing-role", {"role": "gate", "kind": "source meter"}).to_json()
    {'code': 'missing-role', 'facts': {'role': 'gate', 'kind': 'source meter'}}
    """

    code: str
    facts: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.facts, Mapping):
            raise TypeError(f"the facts of a problem are a map, not {self.facts!r}")
        object.__setattr__(self, "facts", MappingProxyType(_frozen(self.facts)))

    def to_json(self) -> dict:
        return {"code": self.code, "facts": _plain(self.facts)}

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
        return (type(self), (self.code, _plain(self.facts)))

    def __hash__(self) -> int:
        return hash(self.code)
