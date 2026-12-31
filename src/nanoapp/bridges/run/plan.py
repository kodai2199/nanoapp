"""The form's plan: the levels the run will set and the author's drawings, asked of the control as the
form changes."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from nanoapp_core.formcheck import PlanResult
from nanoapp_core.runcontrol import Request
from PySide6.QtCore import QObject, QTimer

from nanoapp.bridges.run.parts import Face

log = logging.getLogger("nanoapp.run")

# the wait after the last change before the worker is asked: typing a number is many changes
DEBOUNCE_MS = 250


class RunPlan:
    """Owns the `plan` and the `drawings` the page draws. `plan`, for an experiment that declares one:
    each pick's or parameter's levels (thinned by the worker), their full `counts`, `points` (what
    the plan says the run measures, else the most levels of a key) and the `seconds` the run is
    expected to take (None when the plan gives no time); `drawings`, for one that declares any:
    heading name (or "" for the fields with no heading) to the author's paths. Each is `{}` when
    there is nothing to draw: none declared, a form that does not fit, or a plan that failed (the
    form's own check shows the first, the log the last); a drawing the worker left out has no
    entry. One ask is out at a time; changes made meanwhile are asked in one more, and an answer
    for a form that went on is dropped."""

    def __init__(
        self,
        parent: QObject,
        *,
        hub: Any,
        face: Face,
        declares: Callable[[], bool],
        request: Callable[[], Request | None],
        launch: Callable[..., None],
        launching: Callable[[str], bool],
        drop_launches: Callable[..., None],
        unavailable: Callable[[], str],
        key: str = "plan",
        drawings: str = "drawings",
        in_rows: Callable[[str], str] = str,
    ) -> None:
        self._hub = hub
        self._set = face.publish
        self._is_shut = face.is_shut
        self._declares = declares
        self._request = request
        self._launch = launch
        self._launching = launching
        self._drop_launches = drop_launches
        self._unavailable = unavailable
        self._key, self._drawings = key, drawings  # the two it publishes
        self._in_rows = (
            in_rows  # a list's places in the request as the page numbers them
        )
        self._again = False  # the form changed while an ask was out
        self._shown = False  # a plan or a drawing is on the page
        self.timer = QTimer(parent)
        self.timer.setSingleShot(True)
        self.timer.setInterval(DEBOUNCE_MS)
        self.timer.timeout.connect(self.ask)

    def stop(self) -> None:
        self.timer.stop()

    def reset(self) -> None:
        """The project moved: no ask is owed and no plan stands."""
        self._drop_launches(self._key)
        self._again = False
        self.timer.stop()
        self._clear()

    def schedule(self) -> None:
        """The form changed: ask after the change settles, or clear a plan the form no longer has."""
        if self._is_shut():
            return
        if not self._declares():
            self.timer.stop()
            self._clear()
            return
        self.timer.start()  # restarts the wait

    def moved(self) -> None:
        """The plan is another request's now: the old one goes at once, the new one is asked."""
        self._clear()
        self.schedule()

    def _clear(self) -> None:
        if self._shown:
            self._shown = False
            self._set(**{self._key: {}, self._drawings: {}})

    def ask(self) -> None:
        request, control = self._request(), self._hub.control
        if (
            request is None
            or control is None
            or self._unavailable()
            or not self._declares()
        ):
            self._clear()
            return
        if self._launching(self._key):
            self._again = True
            return
        self._launch(
            self._key,
            lambda: control.plan(request),
            lambda result: self._answered(request, result, None),
            lambda error: self._answered(request, None, error),
        )

    def _answered(
        self, sent: Request, result: PlanResult | None, error: BaseException | None
    ) -> None:
        again, self._again = self._again, False
        if self._is_shut():
            return
        if again or self._request() != sent:  # the form went on: this answer is stale
            self.ask()
            return
        plan, drawings = _shown(result, error, self._in_rows)
        self._shown = bool(plan or drawings)
        self._set(**{self._key: plan, self._drawings: drawings})


def _shown(
    result: PlanResult | None,
    error: BaseException | None,
    in_rows: Callable[[str], str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """What the page gets of an answer: the plan (`levels`, `counts`, `points`, `seconds`) and the
    drawings; `{}` each when there is nothing to draw."""
    if error is not None:
        log.error("The plan was not asked: %s", error)
        return {}, {}
    if result is None or result.problems:
        return {}, {}
    if result.error:
        log.warning("The plan failed: %s", result.error)
        return {}, {}
    drawings = {name: list(found) for name, found in result.drawings.items()}
    if not result.levels:
        return {}, drawings
    return {
        "levels": {in_rows(key): list(found) for key, found in result.levels.items()},
        "counts": {in_rows(key): count for key, count in result.counts.items()},
        "points": result.points
        if result.points is not None
        else max(result.counts.values(), default=0),
        "seconds": result.seconds,
        "rows": result.rows,
    }, drawings
