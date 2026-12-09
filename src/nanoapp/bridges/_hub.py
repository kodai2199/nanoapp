"""The run hub: the one run control of the open project, and what the bridges hop threads with.

`RunHub` is plain Python. It owns the `RunControl` (and, for the queue, a `RunQueue`) of the open
project: made right after the Bench bridge opened its live bench, closed BEFORE that bench is
closed (the core demands that order). The Bench bridge tells it `opened(live)` and `closing()`;
the bridges ask it for the present `control` (None when no project is open) and `subscribe` to hear
it come and go.

`Feed` is the QObject a bridge keeps to hear what happens on other threads (the control's
callbacks, the jobs' ends); `Pipe` and `Notice` are what those threads hold: the feeds, weakly,
never a bridge, so a thread never drops the last reference to a QObject.
"""

from __future__ import annotations

import logging
import threading
import weakref
from collections.abc import Callable, Collection, Mapping
from pathlib import Path
from typing import Any

from nanoapp_core.runcontrol import RunControl
from nanoapp_core.runqueue import RunQueue
from nanoapp_core.runner import SaveTo
from nanoapp_core.settings import plugin_folders
from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot

from nanoapp._shipped import shipped_plugins
from nanoapp.bridges.context import AnyFolder, AppContext

log = logging.getLogger("nanoapp.run")

LEAVE_WAIT = (
    75.0  # longest a closing bench waits for a run to end (the core's own bound is 70)
)
ABANDON_REASON = "The run did not end in time and was abandoned."
BENCH_RUNNING = (
    "connected",
    "connecting",
    "preparing",
)  # an instrument's worker is there
OVER_GRACE = (
    10.0  # what `RunControl.close` and `abandon` may add to the wait they are given
)


def _sentence(error: BaseException) -> str:
    """What the core said, or the name of what went wrong."""
    return (
        str(error).strip().splitlines()[0]
        if str(error).strip()
        else type(error).__name__
    )


def _through(gate: threading.Event, call: Callable[..., None]) -> Callable[..., None]:
    """`call`, while `gate` is open: a control's threads may call back long after the project
    moved on, and what they say must reach nothing then (the pipe is shared by the next one)."""

    def gated(*args: Any) -> None:
        if gate.is_set():
            call(*args)

    return gated


def _nothing(*args: Any) -> None:
    """What a feed holds once released: no closure, no bridge."""


class Feed(QObject):
    """Carries what happens on other threads to the GUI thread (queued signals).

    `changed` (the run view changed), `points(run, [point])`, `lines(run, line)`,
    `layout(run, layout)`
    (the control's callbacks) and `job(job)` (a job ended, handed to `on_job`).
    """

    changed = Signal()
    points = Signal(str, object)
    lines = Signal(str, object)
    layout = Signal(str, object)
    job = Signal(object)
    queue = Signal()

    def __init__(
        self, on_job: Callable[[Any], None] = _nothing, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self.on_job = on_job
        self.job.connect(self._job, Qt.ConnectionType.QueuedConnection)

    @Slot(object)
    def _job(self, job: Any) -> None:
        self.on_job(job)


class Pipe:
    """What the control's threads hold: the feeds, weakly. Callbacks on any thread."""

    def __init__(self) -> None:
        self._feeds: list[weakref.ReferenceType[Feed]] = []
        self._lock = threading.Lock()

    def add(self, feed: Feed) -> None:
        with self._lock:
            self._feeds.append(weakref.ref(feed))

    def _each(self) -> list[Feed]:
        with self._lock:
            alive = [
                feed for feed in (ref() for ref in self._feeds) if feed is not None
            ]
            self._feeds = [weakref.ref(feed) for feed in alive]
        return alive

    def changed(self) -> None:
        for feed in self._each():
            try:
                feed.changed.emit()
            except RuntimeError:  # the bridge is gone
                pass

    def queue_changed(self) -> None:
        for feed in self._each():
            try:
                feed.queue.emit()
            except RuntimeError:  # bridge gone
                pass

    def points(self, run: str | None, points: list) -> None:
        for feed in self._each():
            try:
                feed.points.emit(run or "", points)
            except RuntimeError:
                pass

    def log(self, run: str | None, line: dict) -> None:
        for feed in self._each():
            try:
                feed.lines.emit(run or "", line)
            except RuntimeError:
                pass

    def layout(self, run: str | None, layout: Mapping) -> None:
        for feed in self._each():
            try:
                feed.layout.emit(run or "", layout)
            except RuntimeError:
                pass


class Job:
    """One thing a bridge does off the GUI thread; its result is plain data."""

    def __init__(self, kind: str, key: object, work: Callable[[], Any]) -> None:
        self.kind = kind
        self.key = key
        self.work: Callable[[], Any] = work
        self.outcome: Any = None
        self.error: BaseException | None = None
        self.on_done: Callable[[Job], None] = _nothing
        self.thread = threading.Thread(
            target=self.run, name=f"nanoapp-run-{kind}", daemon=True
        )

    def run(self) -> None:
        try:
            self.outcome = self.work()
        except BaseException as error:  # reported on the GUI thread
            self.error = error
        finally:
            self.work = (
                _nothing  # the thread must not keep what the work captured alive
            )
            on_done, self.on_done = self.on_done, _nothing
            on_done(self)


class Notice:
    """What a job holds to say it ended: the feed, weakly."""

    def __init__(self, feed: Feed) -> None:
        self._feed = weakref.ref(feed)

    def finished(self, job: Job) -> None:
        feed = self._feed()
        if feed is None:
            return
        try:
            feed.job.emit(job)
        except RuntimeError:  # the bridge is gone
            pass


def launch(feed: Feed, kind: str, key: object, work: Callable[[], Any]) -> Job:
    """Start `work` on a thread of its own; the feed's `on_job` gets the job on the GUI thread."""
    job = Job(kind, key, work)
    job.on_done = Notice(feed).finished
    job.thread.start()
    return job


def release_feed(feed: Feed) -> None:
    """Cut what the feed calls back, so the bridge it served dies by reference counting."""
    feed.on_job = _nothing


def _request_uses(request: Any, name: str, drivers: Mapping[str, str]) -> bool:
    """True when `request` names an experiment of the plugin `name`, or picks an instrument
    whose driver comes from it."""
    if str(request.experiment).partition(":")[0] == name:
        return True
    for picks in (request.roles or {}).values():
        for pick in picks if isinstance(picks, tuple) else (picks,):
            if pick is not None and drivers.get(pick.channel.partition(":")[0]) == name:
                return True
    return False


class RunHub:
    """The run control of the open project, and when it lives.

    `control` is None when no project is open (or the bench is closing). `opened(live)` is called
    by the Bench bridge on the GUI thread, right after the live bench opened; `closing()` right
    before it closes, and returns the step to run on the thread that closes the bench (it ends
    the going run first); `shutdown(timeout)` ends everything when the app quits and blocks the
    calling thread for about `timeout` seconds. `subscribe(listener)`: `listener(now, before)`
    is called on the GUI thread whenever the control appears or goes (`before` is the one that
    went, so a bridge can read its last view). `queue` is the project's `RunQueue`: made right after the control, closed right before it.
    """

    def __init__(self, context: AppContext, shell: Any) -> None:
        self._context = context
        self._shell: Any = shell
        self.pipe = Pipe()
        self.queue: Any = None
        self._control: Any = None
        self.unavailable = ""  # why there is no control or queue, when the core said
        self._abandoned: Any = None
        self._ending: list[Any] = []  # let go of, but maybe still ending a run
        self._live: Any = None
        self._folders: list[Path] = []  # the plugin folders the control was made for
        self._gate = (
            threading.Event()
        )  # set while the control made last is the one in view
        self._listeners: list[Callable[[Any, Any], None]] = []
        self._shut = False
        # What Plugins, Experiments and Run tell each other through the hub (GUI thread):
        self._changing: set[str] = set()  # plugins a Plugins job is changing
        # Run's: told when that set changes, so a quit question open can follow it.
        self.on_changing: Callable[[], None] | None = None
        self._building: set[str] = set()  # plugins Experiments is preparing
        self.checking: Any = None  # the request of a form check in flight (Run bridge)
        self._retry = False  # a plugin folders change waits for the hub to go idle
        self._retrying = False  # that retry is scheduled

    @property
    def control(self) -> Any:
        return self._control

    def subscribe(self, listener: Callable[[Any, Any], None]) -> None:
        self._listeners.append(listener)

    def release(self) -> None:
        """Cut what the hub keeps to itself: the listeners and the shell (see `Bench.release`)."""
        self._listeners.clear()
        self.on_changing = None
        self._shell = None

    def _set(self, control: Any) -> None:
        before, self._control = self._control, control
        if before is control:
            return
        self._announce(control, before)

    def _announce(self, now: Any, before: Any) -> None:
        for listener in list(self._listeners):
            try:
                listener(now, before)
            except Exception:
                log.exception("A run hub listener failed")

    def _unavailable(self, sentence: str) -> None:
        """Say why a control or a queue is missing (`""`: nothing is); listeners hear it."""
        if sentence != self.unavailable:
            self.unavailable = sentence
            if self._control is None:
                self._announce(None, None)

    def opened(self, live: Any) -> None:
        """The live bench just opened: make its control (none when no project or user is open)."""
        self._live = live
        self._build(live)

    def renew(self) -> None:
        """The bench stays open (a cancel at the outputs-to-zero sheet) after the run bridge
        abandoned the control: that one is closed for good, so, with the queue first, it is
        closed and another control and queue are made on the same live bench (never two at
        once). Nothing happens for a control that was not abandoned."""
        before = self._control
        if before is None or before is not self._abandoned or self._live is None:
            return
        self._swap(before)

    def reread_plugins(self) -> bool:
        """The plugin folders changed (a folder added or forgotten, the first Git plugin): the
        control, which looks in the folders it was made with, is replaced by one made for the
        present list, on the same live bench. Only while nothing goes, nothing waits in the
        queue and no check is out (the form stays; the queue would be lost). True when it was
        replaced; when it was not for that reason, `idle()` tries again once the hub is idle.
        A plugin that changed inside a folder already listed needs nothing: the core reads it
        again each time."""
        before = self._control
        if before is None or self._live is None or self._shut or self._shell is None:
            return False
        if self._plugin_folders() == self._folders:
            self._retry = False
            return False
        if self.has_work():
            self._retry = True
            return False
        self._retry = False
        self._swap(before)
        return True

    def idle(self) -> None:
        """A bridge saw the run or the queue change (GUI thread): a plugin folders change that had
        to wait is made now when nothing goes, waits or is being checked any more."""
        if (
            self._retry
            and not self._retrying
            and not self._shut
            and not self.has_work()
        ):
            self._retrying = True
            QTimer.singleShot(0, self._reread_later)

    def _reread_later(self) -> None:
        self._retrying = False
        if self._retry:
            self.reread_plugins()

    def _plugin_folders(self) -> list[Path]:
        return plugin_folders(
            self._context.folders.settings,
            self._context.app_root,
            shipped=shipped_plugins(),
        )

    def _swap(self, before: Any) -> None:
        """Close `before` (queue first) and make the control and queue again."""
        self._close_queue()
        self._gate.clear()
        self._control = None
        self._ending.append(before)
        try:
            before.begin_close()
        except Exception:
            log.exception("The abandoned run control did not close")
        self._build(self._live)
        if self._control is None and not self.unavailable:
            self._announce(None, before)

    def uses_plugin(self, name: str) -> bool:
        """True while a run going (or ending), an entry waiting in the queue or being started,
        or a form check in flight uses the plugin `name`: its experiment, or the driver of an
        instrument it picked or holds. A run whose request is not known counts as using every
        plugin."""
        instruments = self._instruments()
        drivers = {i.name: str(i.driver).partition(":")[0] for i in instruments}
        held = [i.name for i in instruments if i.in_use]
        for control in [self._control, *self._ending]:
            if control is None:
                continue
            try:
                view = control.view()
            except Exception:
                continue
            if not view.busy:
                continue
            if view.request is None or _request_uses(view.request, name, drivers):
                return True
            if any(drivers.get(one) == name for one in held):
                return True
        if self.checking is not None and _request_uses(self.checking, name, drivers):
            return True
        queue = self.queue
        if queue is not None:
            if self._queue_starting():
                return True  # the entry popped is not known yet
            try:
                entries = queue.view().entries
            except Exception:
                log.exception("The run queue was not read")
                return False
            for entry in entries:
                if entry.request is not None and _request_uses(
                    entry.request, name, drivers
                ):
                    return True
        return False

    def bench_uses_plugin(self, name: str) -> bool:
        """True while an instrument of the open project's live bench, whose driver comes from the
        plugin `name`, is connected (or connecting): its worker runs in the plugin's environment."""
        return any(
            str(i.driver).partition(":")[0] == name and i.state in BENCH_RUNNING
            for i in self._instruments()
        )

    def _queue_starting(self) -> bool:
        """The queue is checking or starting an entry it popped (`RunQueue.starting`)."""
        try:
            return bool(getattr(self.queue, "starting", False))
        except Exception:
            log.exception("The run queue was not read")
            return True

    def has_work(self) -> bool:
        """True while a run goes (or ends), an entry waits in the queue or is being started, or a
        form check is out: the app may not be replaced then."""
        if self.active_runs() or self.checking is not None:
            return True
        queue = self.queue
        if queue is None:
            return False
        if self._queue_starting():
            return True
        try:
            return bool(queue.view().entries)
        except Exception:
            log.exception("The run queue was not read")
            return True  # not knowing, it says yes

    # Plugin changes and builds, one place for the three bridges.

    def set_changing(self, name: str, on: bool) -> None:
        """Plugins starts (`on`) or ends a job that changes the plugin `name`."""
        (self._changing.add if on else self._changing.discard)(name)
        if self.on_changing is not None:
            try:
                self.on_changing()
            except Exception:
                log.exception("A run hub listener failed")

    def changing_names(self) -> list[str]:
        """The plugins a Plugins job is changing now."""
        return sorted(self._changing)

    def changing(self, name: str) -> bool:
        return name in self._changing

    def set_building(self, name: str, on: bool) -> None:
        """Experiments starts (`on`) or ends building the environment of the plugin `name`."""
        (self._building.add if on else self._building.discard)(name)

    def building(self, name: str) -> bool:
        return name in self._building

    def changing_for(self, request: Any) -> str:
        """The name of a plugin being changed that `request` uses ("" when none)."""
        if not self._changing:
            return ""
        drivers = {i.name: str(i.driver).partition(":")[0] for i in self._instruments()}
        return next(
            (n for n in sorted(self._changing) if _request_uses(request, n, drivers)),
            "",
        )

    def queue_changing(self) -> str:
        """The name of a plugin being changed that an entry of the queue uses ("" when none)."""
        queue = self.queue
        if not self._changing or queue is None:
            return ""
        try:
            entries = queue.view().entries
        except Exception:
            log.exception("The run queue was not read")
            return ""
        for entry in entries:
            if entry.request is not None:
                found = self.changing_for(entry.request)
                if found:
                    return found
        return ""

    def _instruments(self) -> tuple[Any, ...]:
        """The instruments the live bench shows (none when it cannot say)."""
        try:
            return tuple(self._live.view().instruments) if self._live else ()
        except Exception:
            return ()

    def _build(self, live: Any) -> None:
        if self._shut:
            return
        self._abandoned = None
        shell = self._shell
        if shell is None:
            return
        user = shell.current_user()
        project = shell.project
        if user is None or not project:
            return
        self.unavailable = ""
        folders = self._plugin_folders()
        self._folders = folders
        project_folder = user.folder / project
        who = {"folder": user.folder.name, "name": user.settings.name}

        def save(request: Any) -> SaveTo:
            return SaveTo(
                project_folder,
                who,
                project,
                request.name,
                request.sample,
                request.notes,
            )

        weak = weakref.ref(shell)  # the control's threads must not own a QObject

        def exports() -> tuple[str, ...]:
            owner = weak()
            current = owner.current_user() if owner is not None else None
            return (
                tuple(current.settings.export_after_run) if current else ("csv", "png")
            )

        factory = self._context.control_factory or RunControl
        self._gate.clear()  # whatever the one before still says reaches nothing
        gate = self._gate = threading.Event()  # this control's own
        gate.set()
        try:
            control = factory(
                live,
                folders,
                save=save,
                exports=exports,
                on_change=_through(gate, self.pipe.changed),
                on_points=_through(gate, self.pipe.points),
                on_log=_through(gate, self.pipe.log),
                on_layout=_through(gate, self.pipe.layout),
            )
        except Exception as error:
            log.exception("The run control could not be made")
            self._unavailable(_sentence(error))
            return
        self.queue = self._make_queue(control)
        self._set(control)

    def _make_queue(self, control: Any) -> Any:
        factory = self._context.queue_factory or RunQueue
        try:
            return factory(
                control, on_change=_through(self._gate, self.pipe.queue_changed)
            )
        except Exception as error:
            log.exception("The run queue could not be made")
            self.unavailable = _sentence(error)  # told with the control, by `_set`
            return None

    def _close_queue(self) -> None:
        """The queue goes first: nothing is fed to a control that is closing."""
        queue, self.queue = self.queue, None
        if queue is None:
            return
        try:
            queue.close()
        except Exception:
            log.exception("The run queue did not close")

    def abandoned(self, control: Any) -> None:
        """The run bridge abandoned `control` (an explicit "Leave anyway"): whatever closes it
        later waits for nothing."""
        self._abandoned = control

    def closing(self) -> Callable[[], None]:
        """The bench is about to close (GUI thread): nothing sees the control from here on, a
        going run is asked to stop. The step returned ends it and waits (off the GUI thread);
        a run that will not end is abandoned, for the bench is going and its drivers with it.
        The step holds the control and nothing of the hub."""
        control = self._control
        if control is None:
            self._unavailable("")
            return _nothing
        self.unavailable = ""
        self._close_queue()
        self._gate.clear()
        self._ending.append(control)  # its run is active until it ended
        self._set(None)
        control.begin_close()
        gone = control is self._abandoned

        def finish() -> None:
            RunHub._end(control, LEAVE_WAIT, gone)

        return finish

    @staticmethod
    def _end(control: Any, timeout: float, gone: bool = False) -> bool:
        """End `control` within about `timeout` s; one already abandoned (`gone`) is only
        closed, with no wait. A run that does not end is abandoned by force: nothing can follow
        but the bench's close, which stops the driver workers."""
        try:
            if control.close(0.0 if gone else timeout):
                return True
            if not gone:
                log.error("A run did not end in %s seconds: abandoned", timeout)
                control.abandon(ABANDON_REASON, force=True)
        except Exception:
            log.exception("A run control did not close")
        return False

    def shutdown(self, timeout: float) -> bool:
        """The app is quitting: end the going run, giving it `timeout` seconds. The window's own
        close went through the gate (asking, stopping), so by now nothing is normally going; this
        is the forced path (`--check`, a signal, tests). A run that does not end in `timeout` is
        abandoned by force (a few seconds more, bounded by the core); one that ended may take up
        to `OVER_GRACE` more for its exports. False when it had to be abandoned."""
        self._shut = True
        control = self._control
        if control is None:
            return True
        self._close_queue()
        self._gate.clear()
        self._ending.append(control)
        self._set(None)
        return self._end(control, timeout, control is self._abandoned)

    def active_runs(self) -> Collection[Path]:
        """The folders of the runs that are going or ending: from the moment the folder exists
        until the control's `busy` is false, the control's closing included (it is let go of
        then, but its run still writes). A run whose folder is not known yet makes every folder
        active (`AnyFolder`): nothing may complete or rewrite one meanwhile."""
        folders: list[Path] = []
        for control in [self._control, *self._ending]:
            if control is None:
                continue
            try:
                view = control.view()
            except Exception:
                continue
            if not view.busy:
                if control is not self._control:
                    self._ending.remove(control)
                continue
            if view.folder is None:
                return AnyFolder()
            folders.append(Path(view.folder))
        return folders
