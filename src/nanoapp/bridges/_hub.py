"""The run hub: the one run control of the open group, and what the bridges hop threads with.

`RunHub` is plain Python. It owns the `RunControl` (and, for the queue, a `RunQueue`) of the open
group: made right after the Bench bridge opened its live bench, closed BEFORE that bench is
closed (the core demands that order). The Bench bridge tells it `opened(live)` and `closing()`;
the bridges ask it for the present `control` (None when no group is open) and `subscribe` to hear
it come and go.

`Feed` is the QObject a bridge keeps to hear what happens on other threads (the control's
callbacks, the jobs' ends); `Pipe` and `Notice` are what those threads hold: the feeds, weakly,
never a bridge, so a thread never drops the last reference to a QObject.
"""

from __future__ import annotations

import logging
import threading
import weakref
from collections.abc import Callable
from pathlib import Path
from typing import Any

from nanoapp_core.runcontrol import RunControl
from nanoapp_core.runqueue import RunQueue
from nanoapp_core.session import SaveTo
from nanoapp_core.settings import plugin_folders
from PySide6.QtCore import QObject, Qt, Signal, Slot

from nanoapp.bridges.context import AppContext

log = logging.getLogger("nanoapp.run")

LEAVE_WAIT = (
    75.0  # longest a closing bench waits for a run to end (the core's own bound is 70)
)
OVER_GRACE = (
    10.0  # what `RunControl.close` and `abandon` may add to the wait they are given
)


def _nothing(*args: Any) -> None:
    """What a feed holds once released: no closure, no bridge."""


class Feed(QObject):
    """Carries what happens on other threads to the GUI thread (queued signals).

    `changed` (the run view changed), `points(run, [point])`, `lines(run, line)` (the control's
    callbacks) and `job(job)` (a job ended, handed to `on_job`).
    """

    changed = Signal()
    points = Signal(str, object)
    lines = Signal(str, object)
    job = Signal(object)
    queue = Signal()

    def __init__(self, on_job: Callable[[Any], None], parent: QObject) -> None:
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


class RunHub:
    """The run control of the open group, and when it lives.

    `control` is None when no group is open (or the bench is closing). `opened(live)` is called
    by the Bench bridge on the GUI thread, right after the live bench opened; `closing()` right
    before it closes, and returns the step to run on the thread that closes the bench (it ends
    the going run first); `shutdown(timeout)` ends everything when the app quits and blocks the
    calling thread for about `timeout` seconds. `subscribe(listener)`: `listener(now, before)`
    is called on the GUI thread whenever the control appears or goes (`before` is the one that
    went, so a bridge can read its last view). `queue` is the group's `RunQueue`: made right after the control, closed right before it.
    """

    def __init__(self, context: AppContext, shell: Any) -> None:
        self._context = context
        self._shell: Any = shell
        self.pipe = Pipe()
        self.queue: Any = None
        self._control: Any = None
        self._listeners: list[Callable[[Any, Any], None]] = []
        self._shut = False

    @property
    def control(self) -> Any:
        return self._control

    def subscribe(self, listener: Callable[[Any, Any], None]) -> None:
        self._listeners.append(listener)

    def release(self) -> None:
        """Cut what the hub keeps to itself: the listeners and the shell (see `Bench.release`)."""
        self._listeners.clear()
        self._shell = None

    def _set(self, control: Any) -> None:
        before, self._control = self._control, control
        if before is control:
            return
        for listener in list(self._listeners):
            try:
                listener(control, before)
            except Exception:
                log.exception("A run hub listener failed")

    def opened(self, live: Any) -> None:
        """The live bench just opened: make its control (none when no group or user is open)."""
        if self._shut:
            return
        shell = self._shell
        if shell is None:
            return
        user = shell.current_user()
        group = shell.group
        if user is None or not group:
            return
        folders = plugin_folders(self._context.folders.settings, self._context.app_root)
        group_folder = user.folder / group
        who = {"folder": user.folder.name, "name": user.profile.name}

        def save(request: Any) -> SaveTo:
            return SaveTo(
                group_folder, who, group, request.name, request.sample, request.notes
            )

        weak = weakref.ref(shell)  # the control's threads must not own a QObject

        def exports() -> tuple[str, ...]:
            owner = weak()
            current = owner.current_user() if owner is not None else None
            return (
                tuple(current.profile.export_after_run) if current else ("csv", "png")
            )

        factory = self._context.control_factory or RunControl
        try:
            control = factory(
                live,
                folders,
                save=save,
                exports=exports,
                on_change=self.pipe.changed,
                on_points=self.pipe.points,
                on_log=self.pipe.log,
            )
        except Exception:
            log.exception("The run control could not be made")
            return
        self.queue = self._make_queue(control)
        self._set(control)

    def _make_queue(self, control: Any) -> Any:
        factory = self._context.queue_factory or RunQueue
        try:
            return factory(control, on_change=self.pipe.queue_changed)
        except Exception:
            log.exception("The run queue could not be made")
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

    def closing(self) -> Callable[[], None]:
        """The bench is about to close (GUI thread): nothing sees the control from here on, a
        going run is asked to stop. The step returned ends it and waits (off the GUI thread);
        a run that will not end is abandoned, for the bench is going and its drivers with it."""
        control = self._control
        if control is None:
            return _nothing
        self._close_queue()
        self._set(None)
        control.begin_close()

        def finish() -> None:
            self._end(control, LEAVE_WAIT)

        return finish

    @staticmethod
    def _end(control: Any, timeout: float) -> bool:
        try:
            if control.close(timeout):
                return True
            log.error("A run did not end in %s seconds: abandoned", timeout)
            control.abandon("The run did not end in time and was abandoned.")
        except Exception:
            log.exception("A run control did not close")
        return False

    def shutdown(self, timeout: float) -> bool:
        """The app is quitting: end the going run. Blocks for about `timeout` seconds at most
        (the core adds up to `OVER_GRACE` to the wait it is given); False when it had to be
        abandoned."""
        self._shut = True
        control = self._control
        if control is None:
            return True
        self._close_queue()
        self._set(None)
        return self._end(control, max(timeout - OVER_GRACE, 0.0))

    def active_runs(self) -> list[Path]:
        """The folder of the run that is going (until its loan is back and it is closed)."""
        control = self._control
        if control is None:
            return []
        try:
            view = control.view()
        except Exception:
            return []
        return [Path(view.folder)] if view.busy and view.folder is not None else []
