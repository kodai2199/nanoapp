"""The bench bridge: the live bench of the open group, shown to QML as plain lists and maps.

One `LiveBench` lives while a group is open. Everything that can wait (finding the plugins,
opening, closing) runs on a thread of this bridge; the core calls `on_change` from its own
threads, and that is forwarded to the GUI thread by a queued signal, where the view is read,
converted, compared with what QML holds and only what changed is announced. Numbers are
formatted here, by `format_reading` and `short_number`. A refusal of the core is the signal
`refused(action, code, detail)`, except those a field shows in place (`setLimit`, `setValue`).
"""

from __future__ import annotations

import functools
import math
import os
import signal
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from nanoapp_core import bench as bench_module
from nanoapp_core import plugins as plugins_module
from nanoapp_core.live import BenchRefused, BenchView, LiveBench, RoleView
from nanoapp_core.settings import instruments_path, plugin_folders
from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot

from nanoapp.bridges.base import Bridge, reason
from nanoapp.bridges.context import AppContext, log
from nanoapp.bridges.settings import Settings
from nanoapp.bridges.shell import Shell

DASH = "–"
COUNTDOWN_MS = 250  # how often `warningRemaining` is read again while a warning is open
CLOSE_WAIT = 90.0  # how long a close, or quitting, waits for a job of this bridge (the core's own bound is 60)

_PREFIXES = {
    -15: "f",
    -12: "p",
    -9: "n",
    -6: "µ",
    -3: "m",
    0: "",
    3: "k",
    6: "M",
    9: "G",
}
_LOOK = {
    "connected": "ok",
    "preparing": "busy",
    "connecting": "busy",
    "not reachable": "bad",
    "not responding": "bad",
}
_BASE_UNITS = {"V", "A", "Ohm", "Ω", "W", "S", "Hz", "s", "F", "H", "C", "J"}
_ROLE_WAITS = ("no-limits", "limits-incomplete", "missing", "not-safe")
_INSTRUMENT_WAITS = ("not-connected", "connecting")


def _finite(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _prefixed(unit: str) -> bool:
    """A unit that carries its SI prefix already ("mV", "nA"): it is not scaled again."""
    return len(unit) > 1 and unit[0] in "fpnµumkMG" and unit[1:] in _BASE_UNITS


def format_reading(value: float | None, unit: str) -> tuple[str, str]:
    """``(number, unit)`` as a person reads a reading; the decimal mark is always a point.

    Volts are fixed, three decimals ("0.100"); anything else is engineering notation with
    three significant digits and an SI prefix from f to G on the unit ("48.3", "nA"); an
    exact zero is "0". A missing or not finite value is a dash with the plain unit. A unit
    that has a prefix already ("mV") keeps it and the number is not scaled.
    """
    if not _finite(value):
        return DASH, unit
    assert value is not None
    if unit == "V":
        text = f"{value:.3f}"
        return ("0.000" if float(text) == 0 else text), unit
    if value == 0:
        return "0", unit
    number = Decimal(repr(float(value)))
    # round to three significant digits first, so 999.5e-9 becomes 1.00e-6, not "1000" n
    rounded = number.quantize(
        Decimal(1).scaleb(number.adjusted() - 2), rounding=ROUND_HALF_UP
    )
    if _prefixed(unit):
        return format(rounded, "f"), unit
    group = max(-15, min(9, rounded.adjusted() // 3 * 3)) if unit else 0
    scaled = rounded.scaleb(-group)
    text = format(scaled.quantize(Decimal(1).scaleb(scaled.adjusted() - 2)), "f")
    return text, _PREFIXES[group] + unit


def short_number(value: float | None) -> str:
    """The shortest text that reads back to the same number ("25", "0.01"); "" for none.

    No exponent between 1e-9 and 1e9 ("0.00001", not "1e-05").
    """
    if not _finite(value):
        return ""
    text = repr(float(value))  # type: ignore[arg-type]
    if "e" in text and 1e-9 <= abs(value) < 1e9:  # type: ignore[operator]
        text = format(Decimal(text), "f")
    return text[:-2] if text.endswith(".0") else text


def _detail(detail: object) -> str:
    if detail is None:
        return ""
    if isinstance(detail, float):
        return short_number(detail) or str(detail)
    if isinstance(detail, (tuple, list)):
        return " ".join(_detail(part) for part in detail)
    return str(detail)


def _empty() -> dict[str, Any]:
    return {
        "ready": False,
        "nextStep": "",
        "waiting": [],
        "problems": [],
        "instruments": [],
        "roles": [],
        "statusItems": [],
        "searching": False,
        "found": [],
        "searched": [],
        "drivers": [],
        "zeroing": False,
        "notSafe": [],
    }


def _output(role: RoleView, unit: str) -> dict[str, str]:
    """What this bench last set by hand on the channel, shown like a reading."""
    value, shown = format_reading(role.output, unit or "V")
    return {"value": value, "unit": shown}


def _role(
    role: RoleView,
    typed_limits: dict[tuple[str, str], tuple[str, str]],
    typed_set: tuple[str, str] | None,
) -> dict[str, Any]:
    unit = role.setting.unit if role.setting is not None else ""
    readings = []
    for item in role.readings:
        value, shown = format_reading(item.value, item.unit)
        readings.append({"name": item.name, "value": value, "unit": shown})
    stamps = [r.at for r in role.readings if r.at is not None and r.value is not None]
    limits = []
    for limit in role.limits:
        typed = typed_limits.get((role.name, limit.name))
        limits.append(
            {
                "name": limit.name,
                "unit": limit.unit,
                "text": typed[0] if typed else short_number(limit.value),
                "error": typed[1] if typed else "",
            }
        )
    remaining = role.warning_remaining
    return {
        "name": role.name,
        "kind": role.kind,
        "neededBy": list(role.needed_by),
        "channel": role.channel or "",
        "choices": [
            {
                "value": c.value,
                "instrument": c.instrument,
                "channel": c.channel or "",
                "takenBy": c.taken_by or "",
            }
            for c in role.choices
        ],
        "missingCode": role.missing[0] if role.missing else "",
        "missingInstrument": role.missing[1] if role.missing else "",
        "limits": limits,
        "limitsState": role.limits_state,
        "accepted": role.accepted,
        "warningRemaining": -1 if remaining is None else max(0, math.ceil(remaining)),
        "readings": readings,
        "readAt": (
            time.strftime("%H:%M:%S", time.localtime(max(stamps))) if stamps else ""
        ),
        "canSet": role.can_set,
        "cannotSetWhy": role.cannot_set_why or "",
        "setText": typed_set[0] if typed_set else "",
        "setError": typed_set[1] if typed_set else "",
        "walking": role.walk is not None,
        "output": _output(role, unit),
        "walkTarget": (short_number(role.walk.target) if role.walk is not None else ""),
    }


def convert(
    view: BenchView,
    typed_limits: dict[tuple[str, str], tuple[str, str]],
    typed_sets: dict[str, tuple[str, str]],
) -> dict[str, Any]:
    """Everything QML reads, as plain data, from one view of the core."""
    known = {(i.driver, i.address) for i in view.instruments}
    instruments = [
        {
            "name": i.name,
            "driverName": i.driver_name,
            "address": i.address,
            "simulated": i.simulated,
            "status": _LOOK.get(i.state, "idle"),
            "state": i.state,
            "reason": i.reason or "",
            "identity": i.identity or "",
            "channels": list(i.channels),
            "inUse": i.in_use,
            "problem": i.problem or "",
        }
        for i in view.instruments
    ]
    return {
        "ready": view.ready,
        "nextStep": view.next,
        "waiting": [_waiting(w) for w in view.waiting],
        "problems": [{"code": p.code, "detail": list(p.detail)} for p in view.problems],
        "instruments": instruments,
        "roles": [_role(r, typed_limits, typed_sets.get(r.name)) for r in view.roles],
        "statusItems": [
            {
                "name": i["name"],
                "status": i["status"],
                "state": i["state"],
                "simulated": i["simulated"],
            }
            for i in instruments
            if i["inUse"]
        ],
        "searching": view.search.searching,
        "found": [
            {
                "driver": f.driver,
                "driverName": f.driver_name,
                "address": f.address,
                "description": f.description or "",
                "simulated": f.simulated,
                "known": (f.driver, f.address) in known,
            }
            for f in view.search.found
        ],
        "searched": [
            {"driverName": s.driver_name, "outcome": s.outcome, "detail": s.detail}
            for s in view.search.searched
        ],
        "drivers": [
            {
                "driver": d.driver,
                "name": d.name,
                "simulated": d.simulated,
                "canSearch": d.can_search,
                "problem": d.problem or "",
                "needs": list(d.needs),
            }
            for d in view.drivers
        ],
        "zeroing": view.zero.state == "running",
        "notSafe": _not_safe(view.zero.not_safe),
    }


def _waiting(item: Any) -> dict[str, str]:
    """One reason the bench is not ready: the role and the instrument it is about, if any."""
    role = item.detail if item.code in _ROLE_WAITS else ""
    instrument = item.instrument or (
        item.detail if item.code in _INSTRUMENT_WAITS else ""
    )
    return {"code": item.code, "role": role, "instrument": instrument}


def _not_safe(items: Any) -> list[dict[str, str]]:
    """A channel that could not be made safe; `value` is what it was left at, when known."""
    found = []
    for n in items:
        value, unit = ("", "") if n.value is None else format_reading(n.value, "V")
        found.append(
            {
                "role": n.role,
                "channel": n.channel,
                "reason": n.reason,
                "value": value,
                "unit": unit,
                "detail": "",
            }
        )
    return found


def _failed_entry(text: str) -> dict[str, str]:
    """The `notSafe` entry of a close that raised or did not finish: nothing is known."""
    return {
        "role": "",
        "channel": "",
        "reason": "close-failed",
        "value": "",
        "unit": "",
        "detail": text,
    }


def _file_names(path: Any) -> set[str]:
    """Every name and alias in this PC's instruments file, lower-cased (nothing on any failure)."""
    try:
        items = bench_module.load_instruments(path)
    except OSError, bench_module.BenchError:
        return set()
    names = set()
    for name, item in items.items():
        names.add(name.casefold())
        names.update(alias.casefold() for alias in item.aliases)
    return names


def _safely(nothing: Any = None) -> Callable:
    """Wrap a slot so nothing unexpected leaves it: it is logged, shown in `problems`, and
    the slot returns ``nothing``."""

    def wrap(slot: Callable) -> Callable:
        @functools.wraps(slot)
        def run(self: Bench, *args: Any) -> Any:
            try:
                return slot(self, *args)
            except Exception as error:
                self._internal_error(slot.__name__, error)
            return nothing

        return run

    return wrap


def _end_workers(live: Any) -> None:
    """Last resort: end the worker processes `live` reports (the app is quitting)."""
    try:
        pids = list(live.pids())
    except Exception:
        return
    for pid in pids:
        try:
            os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        except OSError:
            pass
    log.warning("Bench workers ended by pid at quit: %s", pids)


class _Job:
    """One thing the bridge does off the GUI thread: opening or closing a live bench.

    A job can be abandoned while it runs (a person left before the open ended): its result is
    then not delivered and a bench it opened is closed by its own thread.
    """

    def __init__(
        self, kind: str, key: tuple | None, work: Callable[[_Job], Any]
    ) -> None:
        self.kind = kind
        self.key = key
        self.work = work
        self.gen = 0
        self.live: Any = None  # the live bench, as soon as there is one
        self.names: set[str] = set()  # the names of this PC's instruments file
        self.outcome: Any = None
        self.error: BaseException | None = None
        self.lock = threading.Lock()
        self.done = False
        self.abandoned = False
        self.thread = threading.Thread(
            target=self.run, name=f"nanoapp-bench-{kind}", daemon=True
        )
        self.on_done: Callable[[_Job], None] = lambda job: None

    def run(self) -> None:
        try:
            self.outcome = self.work(self)
        except BaseException as error:  # reported on the GUI thread
            self.error = error
        with self.lock:
            self.done = True
            abandoned = self.abandoned
        if not abandoned:
            self.on_done(self)
        elif self.kind == "open" and self.error is None and self.outcome is not None:
            try:
                self.outcome.close()
            except Exception:
                log.exception("An abandoned bench did not close")

    def abandon(self) -> bool:
        """Give the job up; False when it has ended already (its result is on its way)."""
        with self.lock:
            if self.done:
                return False
            self.abandoned = True
            return True


class _Relay(QObject):
    """Carries what happens on other threads to the GUI thread (a queued signal each)."""

    core_changed = Signal(int)
    job_finished = Signal(object)

    def __init__(
        self,
        on_core: Callable[[int], None],
        on_job: Callable[[Any], None],
        parent: QObject,
    ) -> None:
        super().__init__(parent)
        self._on_core = on_core
        self._on_job = on_job
        queued = Qt.ConnectionType.QueuedConnection
        self.core_changed.connect(self._core, queued)
        self.job_finished.connect(self._job, queued)

    @Slot(int)
    def _core(self, gen: int) -> None:
        self._on_core(gen)

    @Slot(object)
    def _job(self, job: Any) -> None:
        self._on_job(job)


class Bench(Bridge):
    """The live bench of the group that is open.

    It is also the gate of the group: every way out of it (the Shell's, the Finder's, removing
    the user or group, moving the data, switching the simulated instruments) asks `request`
    first. While a bench is there, the way out is kept as the pending change; the bench is
    closed (outputs to zero) and the change is made only when that ended safely. A close that
    leaves channels not safe, or that fails, keeps the change pending: `leaveStuck` is
    emitted and `notSafe` says why; `leave()` (or asking again) tries once more,
    `leaveAnyway()` makes the pending change anyway, `cancelLeave()` drops it.
    """

    activeChanged = Signal()
    openingChanged = Signal()
    closingChanged = Signal()
    readyChanged = Signal()
    nextStepChanged = Signal()
    waitingChanged = Signal()
    problemsChanged = Signal()
    instrumentsChanged = Signal()
    rolesChanged = Signal()
    statusItemsChanged = Signal()
    searchingChanged = Signal()
    foundChanged = Signal()
    searchedChanged = Signal()
    driversChanged = Signal()
    zeroingChanged = Signal()
    notSafeChanged = Signal()
    refused = Signal(str, str, str)  # action, code, detail
    left = Signal()
    leaveStuck = Signal()

    def __init__(
        self,
        context: AppContext,
        shell: Shell,
        settings: Settings,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(context, parent)
        self._shell = shell
        self._data = _empty()
        self._view: BenchView | None = None
        self._active = False
        self._opening = False
        self._closing = False
        self._live: Any = None
        self._live_key: tuple | None = None
        self._live_gen = 0
        self._gen = 0
        self._job: _Job | None = None
        self._parked: tuple | None = None  # a key whose open failed: not tried again
        self._pending: Callable[[], None] | None = (
            None  # the way out waiting for the close
        )
        self._pending_hold = (
            False  # the pending change is one after which no bench opens
        )
        self._hold = (
            False  # no bench opens (the window is closing) until the group moves
        )
        self._stuck_live: Any = None  # a bench that closed with channels not safe
        self._stuck: list[dict[str, str]] = []
        self._open_error = ""
        self._internal_slot = (
            ""  # an unexpected failure of a slot, until the bench changes
        )
        self._internal_view = ""  # one of the conversion, until the next that works
        self._known_names: set[str] = (
            set()
        )  # names this PC's instruments have had, lower-cased
        self._typed_limits: dict[tuple[str, str], tuple[str, str]] = {}
        self._typed_sets: dict[str, tuple[str, str]] = {}
        self._error_details: dict[tuple[str, str], str] = {}  # (role, limit | "")
        self._shut = False
        self._last_group = shell.group
        self._timer = QTimer(self)
        self._timer.setInterval(COUNTDOWN_MS)
        self._timer.timeout.connect(self._refresh)
        self._close_timer = QTimer(self)
        self._close_timer.setSingleShot(True)
        self._close_timer.timeout.connect(self._close_timed_out)
        self._relay = _Relay(self._on_core_changed, self._on_job, self)
        shell.gate = self.request
        settings.report = self.refused.emit
        shell.groupChanged.connect(self._group_moved)
        shell.userChanged.connect(self._sync)
        settings.showSimulatedChanged.connect(self._sync)

    # Properties.

    active = Property(bool, lambda self: self._active, notify=activeChanged)
    opening = Property(bool, lambda self: self._opening, notify=openingChanged)
    closing = Property(bool, lambda self: self._closing, notify=closingChanged)
    ready = Property(bool, lambda self: self._data["ready"], notify=readyChanged)
    nextStep = Property(
        str, lambda self: self._data["nextStep"], notify=nextStepChanged
    )
    waiting = Property(
        "QVariantList", lambda self: self._data["waiting"], notify=waitingChanged
    )
    problems = Property(
        "QVariantList", lambda self: self._problems(), notify=problemsChanged
    )
    instruments = Property(
        "QVariantList",
        lambda self: self._data["instruments"],
        notify=instrumentsChanged,
    )
    roles = Property(
        "QVariantList", lambda self: self._data["roles"], notify=rolesChanged
    )
    statusItems = Property(
        "QVariantList",
        lambda self: self._data["statusItems"],
        notify=statusItemsChanged,
    )
    searching = Property(
        bool, lambda self: self._data["searching"], notify=searchingChanged
    )
    found = Property(
        "QVariantList", lambda self: self._data["found"], notify=foundChanged
    )
    searched = Property(
        "QVariantList", lambda self: self._data["searched"], notify=searchedChanged
    )
    drivers = Property(
        "QVariantList", lambda self: self._data["drivers"], notify=driversChanged
    )
    zeroing = Property(bool, lambda self: self._data["zeroing"], notify=zeroingChanged)
    notSafe = Property(
        "QVariantList", lambda self: self._not_safe_now(), notify=notSafeChanged
    )

    # Where plugins are looked for (also folders that are not there yet), for the empty state.
    pluginFolders = Property(
        "QVariantList", lambda self: self._plugin_places(), constant=True
    )

    def _plugin_places(self) -> list[str]:
        places = [self._context.folders.settings / "plugins"]
        if self._context.app_root is not None:
            places.insert(0, self._context.app_root / "plugins")
        return [str(place) for place in places]

    def _problems(self) -> list[dict[str, Any]]:
        extra = []
        if self._open_error:
            extra.append({"code": "open-failed", "detail": [self._open_error]})
        internal = self._internal_slot or self._internal_view
        if internal:
            extra.append({"code": "internal", "detail": [internal]})
        return extra + self._data["problems"]

    def _not_safe_now(self) -> list[dict[str, str]]:
        return self._stuck or self._data["notSafe"]

    def _set_flag(self, name: str, value: bool) -> None:
        if getattr(self, f"_{name}") != value:
            setattr(self, f"_{name}", value)
            getattr(self, f"{name}Changed").emit()

    def _internal_error(
        self, where: str, error: BaseException, view: bool = False
    ) -> None:
        """An unexpected failure: written to the log with its traceback, shown as a problem;
        the bridge goes on with what it showed last."""
        log.error("Bench %s failed: %s", where, error, exc_info=error)
        text = f"{type(error).__name__}: {error}"
        before = self._problems()
        if view:
            self._internal_view = text
        else:
            self._internal_slot = text
        if self._problems() != before:
            self.problemsChanged.emit()

    # Life.

    def _desired(self) -> tuple | None:
        """The bench wanted now: ``(user, group, simulated)``, or None for none."""
        user = self._shell.current_user()
        if user is None or not self._shell.group:
            return None
        return (
            user.folder.name,
            self._shell.group,
            bool(self._context.settings.simulated),
        )

    def _group_moved(self) -> None:
        self._hold = False
        group, self._last_group = self._last_group, self._shell.group
        if group and group != self._last_group:
            self.left.emit()
        self._sync()

    def _sync(self) -> None:
        """Bring the live bench to what the Shell and the settings ask, one step at a time."""
        if (
            self._shut
            or self._hold
            or self._job is not None
            or self._stuck_live is not None
        ):
            return
        want = self._desired()
        if self._live is not None:
            if want != self._live_key:  # a way out that did not ask the gate
                self._start_close(self._live)
            return
        if self._parked is not None:
            if want == self._parked:
                return
            self._parked = None
            if self._open_error:
                self._open_error = ""
                self.problemsChanged.emit()
        if want is not None:
            self._start_open(want)

    def _start(self, job: _Job) -> None:
        self._job = job
        job.on_done = self._finished_off_thread
        job.thread.start()

    def _finished_off_thread(self, job: _Job) -> None:
        try:
            self._relay.job_finished.emit(job)
        except RuntimeError:  # the bridge is gone
            pass

    def _start_open(self, key: tuple) -> None:
        user = self._shell.current_user()
        assert user is not None
        try:
            workspace = self._context.workspace
            bench_path = workspace.bench_path(user, key[1])
            earlier = replace(
                user,
                profile=replace(
                    user.profile, last_group=self._shell.previous_group or None
                ),
            )
            seed = workspace.bench_candidates(earlier, key[1])
        except ValueError as error:
            self._open_failed(key, error)
            return
        self._gen += 1
        gen = self._gen
        context = self._context
        factory = context.live_factory or LiveBench
        names_path = instruments_path(context.folders.settings)

        def work(job: _Job) -> Any:
            job.names = _file_names(names_path)
            found = plugins_module.find(
                plugin_folders(context.folders.settings, context.app_root)
            )
            live = factory(
                instruments_path=names_path,
                bench_path=bench_path,
                plugins=found,
                simulated=key[2],
                on_change=lambda parts: self._notify(gen),
                seed=seed,
            )
            job.live = live
            try:
                live.open()
            except BaseException:
                try:
                    live.close()
                except Exception:
                    log.exception("A bench that failed to open did not close")
                raise
            return live

        job = _Job("open", key, work)
        job.gen = gen
        self._set_flag("opening", True)
        self._start(job)

    def _start_close(self, live: Any) -> None:
        job = _Job("close", self._live_key, lambda job: live.close())
        job.live = live
        self._set_flag("closing", True)
        self._start(job)
        self._close_timer.start(int(CLOSE_WAIT * 1000))

    def _notify(self, gen: int) -> None:
        """The core's `on_change`, on a thread of the core's: hand over to the GUI thread."""
        try:
            self._relay.core_changed.emit(gen)
        except RuntimeError:  # the bridge is gone
            pass

    def _on_core_changed(self, gen: int) -> None:
        if self._live is not None and gen == self._live_gen and not self._closing:
            self._refresh()

    def _on_job(self, job: _Job) -> None:
        if job is not self._job or self._shut:
            return
        self._job = None
        job.thread.join()
        if job.kind == "open":
            self._opened(job)
        else:
            self._close_timer.stop()
            if job.error is not None:
                log.error("Bench not closed cleanly: %s", job.error, exc_info=job.error)
                entries = [_failed_entry(f"{type(job.error).__name__}: {job.error}")]
            else:
                entries = _not_safe(job.outcome or ())
            self._close_ended(job.live, entries)

    def _close_timed_out(self) -> None:
        job = self._job
        if job is None or job.kind != "close" or not job.abandon():
            return
        self._job = None
        log.error("The bench did not close in %s seconds", CLOSE_WAIT)
        self._close_ended(job.live, [_failed_entry("did not finish in time")])

    def _open_failed(self, key: tuple, error: BaseException) -> None:
        log.error("Bench not opened: %s", error, exc_info=error)
        self._parked = key
        self._open_error = str(error) or type(error).__name__
        self.problemsChanged.emit()
        self.refused.emit("open", "internal", self._open_error)

    def _opened(self, job: _Job) -> None:
        self._set_flag("opening", False)
        self._known_names |= job.names
        if job.error is not None:
            self._open_failed(job.key, job.error)
            if self._pending is not None:
                self._run_pending()
            else:
                self._sync()
            return
        self._live = job.outcome
        self._live_key = job.key
        self._live_gen = job.gen
        if self._pending is not None:  # asked to go while the open ended: close at once
            self._start_close(self._live)
            return
        self._set_flag("active", True)
        self._refresh()
        self._sync()

    def _close_ended(self, live: Any, entries: list[dict[str, str]]) -> None:
        """A close is over: stuck when it says so, else make the pending change."""
        self._live = None
        self._live_key = None
        self._set_flag("closing", False)
        self._set_flag("active", False)
        self._reset()
        if entries:
            self._stuck_live = live
            self._stuck = entries
            self.notSafeChanged.emit()
            self.leaveStuck.emit()
            return
        self._run_pending()

    def _run_pending(self) -> None:
        """Nothing is open any more: make the pending change (if any), then look again."""
        change, self._pending = self._pending, None
        self._hold, self._pending_hold = self._pending_hold, False
        had = bool(self._stuck)
        self._stuck_live, self._stuck = None, []
        if had:
            self.notSafeChanged.emit()
        if change is not None:
            try:
                change()
            except Exception as error:
                self._internal_error("change", error)
        self._sync()

    def _reset(self) -> None:
        """Nothing is shown any more: what QML holds goes back to empty."""
        self._timer.stop()
        self._view = None
        self._typed_limits.clear()
        self._typed_sets.clear()
        self._error_details.clear()
        self._internal_view = ""
        self._internal_slot = ""
        self._known_names.clear()
        self._publish(_empty())

    def request(self, change: Callable[[], None], hold: bool = False) -> bool:
        """The gate of the group. True: a bench is there, `change` is kept (it replaces any
        other) and is made when the bench has closed safely; False: nothing is open, the
        caller makes the change itself. `hold`: no bench opens after it (a closing window)
        until the group moves."""
        if self._shut:
            return False
        job = self._job
        if self._live is None and job is None and self._stuck_live is None:
            return False
        self._pending, self._pending_hold = change, hold
        if job is not None:
            if job.kind == "open" and job.abandon():  # nothing was set yet: go now
                self._job = None
                self._set_flag("opening", False)
                self._run_pending()
            return True  # a close is on its way, or the open's end will start it
        self._start_close(self._stuck_live if self._live is None else self._live)
        return True

    @Slot()
    @_safely()
    def leave(self) -> None:
        """Leave the group (closing the bench first); asked again after a stuck close, it tries again."""
        self._shell.leaveGroup()

    @Slot()
    @_safely()
    def leaveAnyway(self) -> None:
        """After `leaveStuck`: make the pending change although channels are not safe."""
        if self._stuck_live is not None:
            self._run_pending()
        elif self._job is None:
            self.leave()

    @Slot()
    @_safely()
    def cancelLeave(self) -> None:
        """After `leaveStuck`: drop the pending change and open the bench of the group again."""
        if self._stuck_live is not None:
            self._pending = None
            self._run_pending()

    def shutdown(self) -> None:
        """Close the bench and wait for it (the app is quitting); safe twice."""
        self._shut = True
        self._timer.stop()
        self._close_timer.stop()
        job, self._job = self._job, None
        live, self._live = self._live, None
        if job is not None:
            job.thread.join(CLOSE_WAIT)
            if job.thread.is_alive() and job.abandon():
                log.error("A bench job did not end in %s seconds", CLOSE_WAIT)
                if job.live is not None:
                    _end_workers(job.live)
                return
            if job.kind == "open" and job.error is None and job.outcome is not None:
                live = job.outcome
            elif job.kind == "close":
                live = None
        if live is not None:
            try:
                live.close()
            except Exception:
                log.exception("The bench did not close")

    # The view.

    def _refresh(self) -> None:
        live = self._live
        if live is None or self._closing:
            return
        try:
            view = live.view()
            data = convert(view, self._typed_limits, self._typed_sets)
        except Exception as error:
            self._internal_error("view", error, view=True)
            return
        if self._internal_view:
            self._internal_view = ""
            self.problemsChanged.emit()
        self._view = view
        self._known_names |= {i["name"].casefold() for i in data["instruments"]}
        self._publish(data)
        warned = any(r.warning_remaining is not None for r in view.roles)
        if warned != self._timer.isActive():
            self._timer.start() if warned else self._timer.stop()

    def _publish(self, new: dict[str, Any]) -> None:
        """Keep `new`, and say only what is different from what QML holds."""
        changed = [k for k, value in new.items() if self._data[k] != value]
        self._data.update(new)
        for key in changed:
            getattr(self, f"{key}Changed").emit()

    # Slots: each returns at once.

    def _try(self, method: str, *args: Any) -> tuple[str, str] | None:
        """Call the core; None when it worked, else ``(code, detail)`` of why not."""
        live = self._live
        if live is None or self._closing:
            return "closed", ""
        try:
            getattr(live, method)(*args)
        except BenchRefused as error:
            return error.code, _detail(error.detail)
        except OSError as error:
            log.warning("Bench %s failed: %s", method, error, exc_info=error)
            return "os-error", reason(error)
        except Exception as error:
            self._internal_error(method, error)
            return "internal", f"{type(error).__name__}: {error}"
        return None

    def _act(
        self,
        action: str,
        method: str,
        *args: Any,
        done: Callable[[], None] | None = None,
    ) -> bool:
        """Call the core for a slot; a refusal is `refused`. True when it worked."""
        failure = self._try(method, *args)
        if failure is not None:
            self.refused.emit(action, *failure)
        elif done is not None:
            done()
        self._refresh()
        return failure is None

    def _clear_set(self, role: str | None = None) -> None:
        """Forget the text a refused `setValue` left (of `role`, or of every role)."""
        for name in [role] if role is not None else list(self._typed_sets):
            self._typed_sets.pop(name, None)
            self._error_details.pop((name, ""), None)

    @Slot(str, str, str)
    @_safely()
    def addInstrument(self, name: str, driver: str, address: str) -> None:
        self._act("addInstrument", "add_instrument", name, driver, address)

    @Slot(str, str)
    @_safely()
    def renameInstrument(self, name: str, newName: str) -> None:
        if self._act("renameInstrument", "rename_instrument", name, newName):
            self._known_names.add(name.casefold())  # it stays an alias

    @Slot(str, str)
    @_safely()
    def setAddress(self, name: str, address: str) -> None:
        self._act("setAddress", "set_address", name, address)

    @Slot(str)
    @_safely()
    def removeInstrument(self, name: str) -> None:
        self._act("removeInstrument", "remove_instrument", name)

    @Slot(str)
    @_safely()
    def connectInstrument(self, name: str) -> None:
        self._act("connectInstrument", "connect", name)

    @Slot(str)
    @_safely()
    def disconnectInstrument(self, name: str) -> None:
        self._act("disconnectInstrument", "disconnect", name)

    @Slot()
    @_safely()
    def connectAll(self) -> None:
        self._act("connectAll", "connect", None)

    @Slot()
    @_safely()
    def disconnectAll(self) -> None:
        self._act("disconnectAll", "disconnect", None)

    @Slot(str, result=str)
    @_safely("")
    def suggestName(self, driver: str) -> str:
        """The first free name for an instrument of `driver`: smu1, smu2, ... or instrument1.

        Free means no instrument of this PC has it or has had it as an alias, those hidden
        because they are simulated included (read when the bench opened).
        """
        view = self._view
        taken = self._known_names | {
            i["name"].casefold() for i in self._data["instruments"]
        }
        source = False
        if view is not None:
            source = any(
                d.driver == driver and "SourceMeter" in d.roles for d in view.drivers
            )
        stem = "smu" if source else "instrument"
        number = 1
        while f"{stem}{number}".casefold() in taken:
            number += 1
        return f"{stem}{number}"

    @Slot()
    @_safely()
    def search(self) -> None:
        self._act("search", "search")

    @Slot()
    @_safely()
    def cancelSearch(self) -> None:
        self._act("cancelSearch", "cancel_search")

    @Slot(str, str)
    @_safely()
    def bind(self, role: str, channel: str) -> None:
        self._act(
            "bind", "bind", role, channel or None, done=lambda: self._clear_set(role)
        )

    @Slot(str, str, str)
    @_safely()
    def setLimit(self, role: str, limit: str, text: str) -> None:
        failure = self._try("set_limit", role, limit, text)
        if failure is None:
            self._typed_limits.pop((role, limit), None)
            self._error_details.pop((role, limit), None)
        else:
            self._typed_limits[(role, limit)] = (text, failure[0])
            self._error_details[(role, limit)] = failure[1]
        self._refresh()

    @Slot(str)
    @_safely()
    def warn(self, role: str) -> None:
        self._act("warn", "warn", role)

    @Slot(str)
    @_safely()
    def acceptNoLimits(self, role: str) -> None:
        self._act("acceptNoLimits", "accept", role)

    @Slot(str)
    @_safely()
    def cancelWarning(self, role: str) -> None:
        self._act("cancelWarning", "cancel_warning", role)

    @Slot(str, str)
    @_safely()
    def setValue(self, role: str, text: str) -> None:
        failure = self._try("set", role, text)
        if failure is None:
            self._clear_set(role)
        else:
            self._typed_sets[role] = (text, failure[0])
            self._error_details[(role, "")] = failure[1]
        self._refresh()

    @Slot(str, str, result=str)
    @_safely("")
    def errorDetail(self, role: str, limit: str) -> str:
        """What goes with the code of a refused limit (or, with `limit` empty, a refused
        "Set to"): the reason of "invalid", the value of "below-output"; "" if none."""
        return self._error_details.get((role, limit), "")

    @Slot(str)
    @_safely()
    def stop(self, role: str) -> None:
        self._act("stop", "stop", role, done=lambda: self._clear_set(role))

    @Slot()
    @_safely()
    def zero(self) -> None:
        self._act("zero", "zero", done=self._clear_set)
