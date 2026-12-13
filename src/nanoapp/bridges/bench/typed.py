"""What a person typed into a limit or a value field and the core refused: kept so the field
shows it again, with the problem the core found."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from nanoapp_core.problems import Problem


class Typed:
    """Owns the refused texts of limits (by role and limit) and of values (by role), each with
    the problem that refused it. `limits` and `sets` are read-only views for the conversion."""

    def __init__(self) -> None:
        self._limits: dict[tuple[str, str], tuple[str, Problem]] = {}
        self._sets: dict[str, tuple[str, Problem]] = {}
        self.limits: Mapping[tuple[str, str], tuple[str, Problem]] = MappingProxyType(
            self._limits
        )
        self.sets: Mapping[str, tuple[str, Problem]] = MappingProxyType(self._sets)

    def limit_refused(self, role: str, limit: str, text: str, problem: Problem) -> None:
        self._limits[(role, limit)] = (text, problem)

    def discard_limit(self, role: str, limit: str) -> None:
        """Forget the text (and refusal) a refused `setLimit` left."""
        self._limits.pop((role, limit), None)

    def set_refused(self, role: str, text: str, problem: Problem) -> None:
        self._sets[role] = (text, problem)

    def clear_set(self, role: str | None = None) -> None:
        """Forget the text a refused `setValue` left (of `role`, or of every role)."""
        for name in [role] if role is not None else list(self._sets):
            self._sets.pop(name, None)

    def clear_list(self, role: str) -> None:
        """The places of a list's channels moved: what was typed and refused under their
        old names is forgotten (the fields show the saved values again)."""
        mine = f"{role}["
        for key in [k for k in self._limits if k[0].startswith(mine)]:
            del self._limits[key]
        for name in [n for n in self._sets if n.startswith(mine)]:
            del self._sets[name]

    def clear(self) -> None:
        self._limits.clear()
        self._sets.clear()
