"""What the person typed into a limit field and the core refused: kept so the field
shows it again, with the problem the core found."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from nanoapp_core.problems import Problem


class Typed:
    """Owns the refused texts of limits (by channel key and limit) and the problem that
    refused each. `limits` is a read-only view for the conversion."""

    def __init__(self) -> None:
        self._limits: dict[tuple[str, str], tuple[str, Problem]] = {}
        self.limits: Mapping[tuple[str, str], tuple[str, Problem]] = MappingProxyType(
            self._limits
        )

    def limit_refused(self, key: str, limit: str, text: str, problem: Problem) -> None:
        self._limits[(key, limit)] = (text, problem)

    def discard_limit(self, key: str, limit: str) -> None:
        """Forget the text (and refusal) a refused `setChannelLimit` left."""
        self._limits.pop((key, limit), None)

    def clear(self) -> None:
        self._limits.clear()
