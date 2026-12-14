"""The plots of the run on show: built from the layout the run (or the form's last check) gave,
or the experiment's own, and fed with the points as they come."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from nanoapp_core.experiments import Offer
from PySide6.QtCore import QObject, QTimer

from nanoapp.bridges.labels import column_labels
from nanoapp.bridges.run.parts import Face, drop_callbacks
from nanoapp_core.plotmodel import plot_spec
from nanoapp.plot import BuiltPlot

GREW_MS = 100  # new curves are told to QML at most ten times a second


class RunPlots:
    """Owns the built plots, the layouts they follow (`layout`: the form's last check, `run_layout`:
    the run's own, kept apart), the experiment they belong to, the points they took (the layout
    cannot change after the first) and the timer that holds back a flood of new curves. It
    publishes `plots` through `publish`, and knows the run only as `started()` (when the run
    on show began, None before any) and the bridge only through the callables it is given."""

    def __init__(
        self,
        parent: QObject,
        *,
        experiments: Any,
        face: Face,
        started: Callable[[], float | None],
    ) -> None:
        self._parent = parent
        self._experiments = experiments
        self._publish = face.publish
        self._get = face.get
        self._language = face.language
        self._started = started
        self._built: list[BuiltPlot] = []
        self.layout: tuple[str, Mapping[str, Any]] | None = None  # (ref, layout)
        self.run_layout: tuple[str, Mapping[str, Any]] | None = (
            None  # the run's own, kept apart from the form's
        )
        self._pending = False  # a curve came while the last plots signal was young
        self._ref = ""  # the experiment the plots belong to
        self._points = 0  # points the plots took: the layout cannot change after
        self.timer = QTimer(parent)
        self.timer.setSingleShot(True)
        self.timer.setInterval(GREW_MS)
        self.timer.timeout.connect(self.due)

    def begin(self, ref: str, layout: Mapping[str, Any] | None) -> None:
        """A run of experiment `ref` began, with its own `layout` (or none yet): its plots."""
        offer = self._experiments.offer(ref) if ref else None
        self._ref = ref
        self.run_layout = (  # the run's own, already announced; the earlier run's gone
            (ref, layout) if layout is not None and ref else None
        )
        self.build(offer)

    def end(self) -> None:
        """The run ended: a family that showed its latest curves follows today's rules."""
        for built in self._built:
            built.end()

    def append(self, points: list) -> None:
        self._points += len(points)
        for built in self._built:
            built.append_rows(points)

    def use_run_layout(self, layout: Mapping[str, Any]) -> None:
        """The running experiment's own layout came: the plots follow it, until the first point."""
        if not self._ref:
            return
        self.run_layout = (self._ref, layout)
        self.apply_layout()

    def relabel(self) -> None:
        """The app's language changed: the plots again, their texts in it."""
        if self._built:
            for built in self._built:
                built.relabel(self._language())
            self._publish(plots=self.entries())

    def release(self) -> None:
        self.timer.stop()
        try:
            self.timer.timeout.disconnect(self.due)
        except RuntimeError, TypeError:  # already cut
            pass
        self._built = []
        self.layout = None
        self._parent = None  # the bridge names this part: no cycle
        drop_callbacks(self)

    def use_layout(self, ref: str, layout: Mapping[str, Any] | None) -> None:
        """The layout (`{"columns", "plots"}`) the form's last check gave experiment `ref`: a
        run of that experiment draws its plots and names its columns from it, not from the
        manifest's, until the run announces its own. None forgets it."""
        self.layout = None if layout is None else (ref, layout)

    def apply_layout(self) -> None:
        """A run is shown and no point has come: build its plots again from the layout."""
        if self._started() is None or self._points:
            return
        offer = self._experiments.offer(self._ref) if self._ref else None
        self.clear()
        self.build(offer)

    def build(self, offer: Offer | None) -> None:
        """The run's plots: the layout's when it has one for this experiment, else the offer's."""
        layout = None
        for kept in (self.run_layout, self.layout):  # the run's own comes first
            if kept is not None and kept[0] == self._ref:
                layout = kept[1]
                break
        labels: Mapping[str, object] = {}
        units: dict[str, str] = {}
        declared: Any = ()
        if layout is not None:
            declared = layout.get("plots") or ()
            columns = [
                c
                for c in layout.get("columns") or ()
                if isinstance(c, Mapping) and "name" in c
            ]
            units = {str(c["name"]): str(c.get("unit") or "") for c in columns}
            labels = column_labels(
                columns, lambda: offer.column_labels if offer is not None else {}
            )
        elif offer is not None:
            declared, units, labels = (
                offer.plots,
                dict(offer.columns),
                offer.column_labels,
            )
        language = self._language()
        built = []
        for plot in declared:
            spec = plot_spec(plot)
            if spec is not None:
                built.append(
                    BuiltPlot(
                        spec,
                        labels,
                        units,
                        language,
                        self._parent,
                        self.grew,
                        rolling=True,
                    )
                )
        self._built = built
        self._points = 0
        self.timer.stop()
        self._pending = False
        self._publish(plots=self.entries())
        if self._get("plot") >= len(built):  # the plot shown is one of the new ones
            self._publish(plot=max(len(built) - 1, 0))

    def entries(self) -> list[dict[str, Any]]:
        return [built.entry() for built in self._built]

    def grew(self) -> None:
        """A family got a curve: the plots' series are told again, the first time at once, then
        at most ten times a second, and the last state always goes out."""
        if self.timer.isActive():
            self._pending = True
            return
        self._publish(plots=self.entries())
        self.timer.start()

    def due(self) -> None:
        if self._pending:
            self._pending = False
            self._publish(plots=self.entries())
            self.timer.start()

    def clear(self) -> None:
        for built in self._built:
            built.delete()
        self._built = []
        self._publish(plots=[])
