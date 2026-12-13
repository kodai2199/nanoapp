"""The words a row and a card are worded with: the labels the offered experiments and analyses declare."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from nanoapp_core.plugins import ParamSpec
from nanoapp.bridges.context import AppContext
from nanoapp.bridges.runs.wording import (
    _analysis_labels,
    _choice_words,
    _declared_labels,
)


class Labels:
    """Owns the declared labels' sources: the `Experiments` offers (once wired) and the
    analyses the last list read found offered. Others ask; nothing else writes them."""

    def __init__(self, context: AppContext) -> None:
        self._context = context
        self._changed: Callable[[], None] | None = None
        self._experiments: Any = None  # declared labels, once wired
        self._offered_specs: list[tuple[Any, list[ParamSpec]]] = []

    @property
    def language(self) -> str:
        return self._context.language

    def declared_from(self, experiments: Any, changed: Callable[[], None]) -> None:
        """Label the parameters with the labels `experiments` offers; `changed()` whenever
        its offers do."""
        self._experiments = experiments
        self._changed = changed
        experiments.offersChanged.connect(changed)

    def release(self) -> None:
        """Stop hearing the offers; forget them and the specs."""
        if self._experiments is not None and self._changed is not None:
            try:
                self._experiments.offersChanged.disconnect(self._changed)
            except RuntimeError, TypeError:
                pass
        self._experiments = self._changed = None
        self._offered_specs = []

    def offered_specs(self, specs: list[tuple[Any, list[ParamSpec]]]) -> None:
        """The analyses a list read found offered."""
        self._offered_specs = specs

    def declared(self) -> dict[str, dict[str, str]]:
        return {
            **_declared_labels(self._offers()),
            **_analysis_labels(self._offered_specs, self._context.language),
        }

    def choices(self) -> dict[str, dict[str, Mapping[str, object]]]:
        """The declared labels of the values of choice parameters, for the app's language."""
        return _choice_words(self._offered_specs, self._context.language)

    def offered(self, ref: str) -> bool:
        """Whether the experiments on offer now include `ref`."""
        return any(offer.get("ref") == ref for offer in self._offers())

    def _offers(self) -> list[Mapping[str, Any]]:
        return self._experiments.offers if self._experiments is not None else []
