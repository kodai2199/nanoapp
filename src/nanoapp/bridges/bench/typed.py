"""What a person typed into a limit or a value field and the core refused: kept so the field
shows it again, with the code of the refusal and its detail."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from nanoapp_core.live.limits import _MAX_STEP_DELAY as STEP_DELAY_MAX
from nanoapp_core.live.views import BenchView

from nanoapp.bridges.bench.words import _detail


class Typed:
    """Owns the refused texts of limits (by role and limit) and of values (by role) and the
    details of the refusals ((role, limit), `""` for a value). `limits` and `sets` are
    read-only views for the conversion."""

    def __init__(self) -> None:
        self._limits: dict[tuple[str, str], tuple[str, str]] = {}
        self._sets: dict[str, tuple[str, str]] = {}
        self._details: dict[tuple[str, str], str] = {}  # (role, limit | "")
        self.limits: Mapping[tuple[str, str], tuple[str, str]] = MappingProxyType(
            self._limits
        )
        self.sets: Mapping[str, tuple[str, str]] = MappingProxyType(self._sets)

    def limit_refused(
        self, role: str, limit: str, text: str, code: str, detail: str
    ) -> None:
        self._limits[(role, limit)] = (text, code)
        self._details[(role, limit)] = _detail(detail)

    def discard_limit(self, role: str, limit: str) -> None:
        """Forget the text (and refusal) a refused `setLimit` left."""
        self._limits.pop((role, limit), None)
        self._details.pop((role, limit), None)

    def set_refused(self, role: str, text: str, code: str, detail: str) -> None:
        self._sets[role] = (text, code)
        self._details[(role, "")] = _detail(detail)

    def clear_set(self, role: str | None = None) -> None:
        """Forget the text a refused `setValue` left (of `role`, or of every role)."""
        for name in [role] if role is not None else list(self._sets):
            self._sets.pop(name, None)
            self._details.pop((name, ""), None)

    def clear_list(self, role: str) -> None:
        """The places of a list's channels moved: what was typed and refused under their
        old names is forgotten (the fields show the saved values again)."""
        mine = f"{role}["
        for key in [k for k in self._limits if k[0].startswith(mine)]:
            del self._limits[key]
        for key in [k for k in self._details if k[0].startswith(mine)]:
            del self._details[key]
        for name in [n for n in self._sets if n.startswith(mine)]:
            del self._sets[name]

    def clear(self) -> None:
        self._limits.clear()
        self._sets.clear()
        self._details.clear()

    def detail(self, role: str, limit: str, view: BenchView | None) -> str:
        """What goes with the code of a refused limit (or, with `limit` empty, a refused
        "Set to"): the reason of "invalid", the value of "below-output"; "" if none. For a value
        the FILE holds and the core refuses (the limit's `fromFile`) it is the reason and the
        bound as text: "too-large 60", for "At most 60 s." """
        typed = self._details.get((role, limit))
        if typed is not None or view is None:
            return typed or ""
        for entry in view.roles:
            for held in entry.limits if entry.name == role else ():
                if held.name == limit and held.error:  # the file holds it, refused
                    return _detail((held.error, STEP_DELAY_MAX))
        return ""
