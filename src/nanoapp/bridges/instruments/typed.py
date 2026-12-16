"""What the person typed into a limit or a value field and the core refused: kept so the field
shows it again, with the problem the core found."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from nanoapp_core.problems import Problem


class Typed:
    """Owns the refused texts of limits (by channel key and limit) and of values set by hand
    (by channel key) and the problem that refused each. `limits` and `sets` are read-only
    views for the conversion."""

    def __init__(self) -> None:
        self._limits: dict[tuple[str, str], tuple[str, Problem]] = {}
        self.limits: Mapping[tuple[str, str], tuple[str, Problem]] = MappingProxyType(
            self._limits
        )
        self._sets: dict[str, tuple[str, Problem]] = {}
        self.sets: Mapping[str, tuple[str, Problem]] = MappingProxyType(self._sets)

    def limit_refused(self, key: str, limit: str, text: str, problem: Problem) -> None:
        self._limits[(key, limit)] = (text, problem)

    def discard_limit(self, key: str, limit: str) -> None:
        """Forget the text (and refusal) a refused `setChannelLimit` left."""
        self._limits.pop((key, limit), None)

    def set_refused(self, key: str, text: str, problem: Problem) -> None:
        self._sets[key] = (text, problem)

    def clear_set(self, key: str) -> None:
        """Forget the text (and refusal) a refused `setValue` left."""
        self._sets.pop(key, None)

    def clear(self) -> None:
        self._limits.clear()
        self._sets.clear()
