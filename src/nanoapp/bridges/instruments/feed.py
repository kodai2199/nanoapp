"""The live view feed: the core's view read, converted, compared with what QML holds and
shown; the countdown timer and the rest after a costly refresh."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from nanoapp_core.live.views import InstrumentsView
from PySide6.QtCore import QObject, QTimer

from nanoapp.bridges.instruments.convert import _empty, convert
from nanoapp.bridges.instruments.listing import Listing
from nanoapp.bridges.instruments.life import Life
from nanoapp.bridges.instruments.problems import Problems
from nanoapp.bridges.instruments.relay import _nothing
from nanoapp.bridges.instruments.typed import Typed
from nanoapp.bridges.context import AppContext

COUNTDOWN_MS = 250  # how often `warningRemaining` is read again while a warning is open
REST_FROM = 0.02  # a refresh for a change of the core that takes longer (seconds) is followed by a rest


class Feed:
    """Owns the view last read, the view's own `notSafe`, the countdown timer and the rest
    timer. It reads the live instruments and the stuck outputs from `life` (and tells it each view
    through `Life.seen`), the refused texts from `typed`; it gives `instruments` and `problems`
    what the view says; `show` is `Bridge.assign`."""

    def __init__(
        self,
        context: AppContext,
        parent: QObject,
        life: Life,
        typed: Typed,
        instruments: Listing,
        problems: Problems,
        show: Callable[..., None],
    ) -> None:
        self._context = context
        self._life = life
        self._typed = typed
        self._instruments = instruments
        self._problems = problems
        self._show = show
        self._view: InstrumentsView | None = None
        self._view_not_safe: list[dict[str, Any]] = []
        self._timer = QTimer(parent)
        self._timer.setInterval(COUNTDOWN_MS)
        self._timer.timeout.connect(self.refresh)
        self._spared_until = 0.0  # a costly refresh is followed by a rest (monotonic)
        self._rest_timer = QTimer(parent)
        self._rest_timer.setSingleShot(True)
        self._rest_timer.timeout.connect(self._rested)

    @property
    def view(self) -> InstrumentsView | None:
        """The view last shown, or None."""
        return self._view

    @property
    def timer(self) -> QTimer:
        """The countdown: runs while a warning, a walk or a zero counts down."""
        return self._timer

    def not_safe(self) -> list[dict[str, Any]]:
        """What `notSafe` shows: the stuck outputs, else the view's own."""
        return self._life.stuck or self._view_not_safe

    def core_changed(self, gen: int) -> None:
        """The core says the instruments of generation `gen` changed (on the GUI thread)."""
        if not self._life.accepts(gen) or self._life.phase == "close":
            return
        wait = self._spared_until - time.monotonic()
        # last refresh was costly: changes since are one, a little later
        if wait > 0:
            if not self._rest_timer.isActive():
                self._rest_timer.start(int(wait * 1000) + 1)
            return
        self._refresh_spared()

    def _rested(self) -> None:
        if (
            self._life.live is not None
            and self._life.phase != "close"
            and not self._life.shut
        ):
            self._refresh_spared()

    def _refresh_spared(self) -> None:
        """Refresh for a change of the core. While a run goes the readings change twenty times a
        second, and QML takes tens of milliseconds to take each one in: refreshing for each would
        leave no time for keys, timers or the other bridges. After a costly refresh the next one waits
        for twice as long as the costly one took."""
        began = time.monotonic()
        self.refresh()
        took = time.monotonic() - began
        self._spared_until = time.monotonic() + 2 * took if took > REST_FROM else 0.0

    def refresh(self) -> None:
        live = self._life.live
        if live is None or self._life.phase == "close":
            return
        try:
            view = live.view()
            data = convert(
                view,
                self._typed.limits,
                self._context.language,
                live.channels.kept(),
                self._typed.sets,
            )
        except Exception as error:  # the bridge keeps showing the last good view
            self._problems.internal("view", error, view=True)
            return
        self._problems.view_ok()
        self._view = view
        self._life.seen(view)
        self._instruments.see(data["instruments"])
        self._publish(data)
        # a countdown of a warning and the estimate of a walk or a zero age with the clock
        timed = (
            any(r.warning_remaining is not None for r in view.roles)
            or view.zero.state == "running"
            or any(r.walk is not None for r in view.roles)
        )
        if timed != self._timer.isActive():
            self._timer.start() if timed else self._timer.stop()

    def _publish(self, new: dict[str, Any]) -> None:
        """Keep `new`; QML is told only what differs. `problems` and `notSafe` are the
        view's own with the bridge's before them."""
        self._problems.of_view(new["problems"])
        self._view_not_safe = new["notSafe"]
        self._show(
            **{**new, "problems": self._problems.current(), "notSafe": self.not_safe()}
        )

    def reset(self) -> None:
        """Nothing shown any more: what QML holds goes back to empty."""
        self._timer.stop()
        self._view = None
        self._publish(_empty())

    def stop(self) -> None:
        """The app is quitting: no more countdown."""
        self._timer.stop()

    def release(self) -> None:
        """Cut what this part keeps to itself: the timers, the view and the callback into the
        bridge."""
        self._show = _nothing
        self._timer.stop()
        self._rest_timer.stop()
        self._view = None
