"""The runs chosen in the list."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from nanoapp.bridges.runs.common import _nothing


class Selection:
    """Owns which runs are chosen (folders, in the order shown) and the anchor a range
    extends from. It reads the folders shown through `shown()` and publishes the choice
    through `publish`; it never touches the rows."""

    def __init__(
        self,
        shown: Callable[[], list[str]],
        publish: Callable[[list[str]], None],
    ) -> None:
        self._shown = shown
        self._publish = publish
        self._chosen: list[str] = []
        self._anchor: str | None = None

    def _set(self, chosen: list[str]) -> None:
        self._chosen = chosen
        self._publish(chosen)

    def prune(self) -> None:
        """The rows shown changed: what is no longer shown is no longer chosen."""
        shown = set(self._shown())
        self._set([one for one in self._chosen if one in shown])
        if self._anchor not in shown:
            self._anchor = None

    def select(self, folder: str) -> None:
        """Choose one run (and make it the anchor of `extend_to`)."""
        if folder in self._shown():
            self._anchor = folder
            self._set([folder])

    def toggle(self, folder: str) -> None:
        """Add a run to the choice, or take it out."""
        shown = self._shown()
        if folder not in shown:
            return
        chosen = set(self._chosen)
        chosen.symmetric_difference_update({folder})
        self._anchor = folder
        self._set([one for one in shown if one in chosen])

    def extend_to(self, folder: str) -> None:
        """Choose every run shown from the anchor to this one, replacing the choice."""
        shown = self._shown()
        if folder not in shown:
            return
        if self._anchor is None or self._anchor not in shown:
            self.select(folder)
            return
        first, last = sorted((shown.index(self._anchor), shown.index(folder)))
        self._set(shown[first : last + 1])

    def select_all(self) -> None:
        self._set(list(self._shown()))

    def clear(self) -> None:
        """Choose nothing."""
        self._anchor = None
        self._set([])

    def reset(self) -> None:
        """Choose nothing, keeping the anchor (the list is read again: pruned then)."""
        self._set([])

    def follow(self, moves: Mapping[str, str]) -> None:
        """Chosen runs went to new folders."""
        self._set([moves.get(one, one) for one in self._chosen])
        if self._anchor in moves:
            self._anchor = moves[self._anchor]

    def release(self) -> None:
        self._anchor = None
        self._set([])
        # the callbacks go into the bridge: let them go, or only a cyclic collection frees it
        self._shown = lambda: []
        self._publish = _nothing
