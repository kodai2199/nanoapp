"""What every worker shares: the protocol output, signs of life, the pause
watcher, the base class that says hello, answers ``describe`` and ``shutdown``."""

from __future__ import annotations

import os
import queue
import sys
import threading
import time
import traceback

from nanoapp_sdk import __version__
from nanoapp_sdk.runtime.engine import (
    _SDK_FOLDER,
    _run_error,
)
from nanoapp_sdk.wire import (
    MESSAGES,
    PROTOCOL,
    Channel,
    ChannelClosed,
    Describe,
    Hello,
    Message,
    RemoteError,
    RunAlive,
    Shutdown,
    decode,
)
from nanoapp_sdk.errors import Aborted
from nanoapp_sdk.tooling.manifest import block_of
from nanoapp_sdk.tooling.strings import translated

ALIVE_EVERY = 0.2  # fewest seconds between two ``run.alive`` notices
_PAUSED_BEAT = (
    0.25  # while paused, how often the watcher looks (a little over ALIVE_EVERY)
)


class Busy(Exception):
    """A second run, or a second start, in a worker that serves one at a time."""


class NotSupported(Exception):
    """The driver has no ``discover``."""


class StaleRun(Exception):
    """A request for a run that is not the active one."""


class NotConnected(Exception):
    """The driver has not been connected."""


class InstrumentHeld(Exception):
    """Another process holds the lock of the instrument."""


class LockFailed(Exception):
    """The lock of the instrument cannot be taken at all."""


class Closing(Exception):
    """The input is closed: the worker is leaving, and touches the instrument no more."""


def _exit(code: int):
    """Leave now, after flushing: a thread of the author must not keep the process alive."""
    for stream in (sys.stderr, sys.__stderr__):
        try:
            stream.flush()
        except (OSError, ValueError, AttributeError):
            pass
    os._exit(code)


def _where(exc: BaseException) -> str | None:
    """``file:line`` of the innermost frame outside the SDK, if there is one."""
    error = _run_error(exc)
    if not error.file or os.path.abspath(error.file).startswith(_SDK_FOLDER):
        return None
    return f"{error.file}:{error.line}"


def _remote(exc: BaseException) -> RemoteError:
    """The error reply for an exception, ``Aborted`` (a ``BaseException``) included."""
    if isinstance(exc, RemoteError):
        return exc
    message = str(exc)
    if isinstance(exc, Aborted) and not message:
        message = "the run was stopped"
    return RemoteError(type(exc).__name__, message, _where(exc))


class _Writer:
    """The protocol output. Runs a callback once the next reply has been written.

    Needed because a handler cannot do something *after* its own reply: the reply is
    written by the Channel when the handler returns.
    """

    def __init__(self, stream):
        self._stream = stream
        self._last = b""
        self._after = None

    def after_reply(self, callback) -> None:
        self._after = callback

    def write(self, data) -> None:
        self._stream.write(data)
        self._last = data

    def flush(self) -> None:
        self._stream.flush()
        after = self._after
        if after is not None and self._is_reply(self._last):
            self._after = None
            after()

    def close(self) -> None:
        self._stream.close()

    @staticmethod
    def _is_reply(data) -> bool:
        try:
            frame = decode(data)
        except ValueError:
            return False
        ident = frame.get("id")
        return (
            isinstance(ident, int)
            and not isinstance(ident, bool)
            and "method" not in frame
        )


class _Alive:
    """``run.alive``: a sign of life, never more often than once per ``ALIVE_EVERY``.

    Called only where the SDK's own code runs between two calls of the author's
    driver (a call that ended, a checkpoint, a wait, a pause): never while a driver method is blocked, so
    that silence means a hung driver.
    """

    def __init__(self, send, run):
        self._send = send
        self._run = run
        self._lock = threading.Lock()
        self._told = float("-inf")
        self.last = (
            time.monotonic()
        )  # when it was last called: the end of input goes by it

    def __call__(self) -> None:
        self.last = now = time.monotonic()
        with self._lock:
            if now - self._told < ALIVE_EVERY:
                return
            self._told = now
        self._send(RunAlive(run=self._run))


class _Beat:
    """The control a ``Link`` uses: the run's, and a sign of life after each wait."""

    def __init__(self, control, alive):
        self._control = control
        self._alive = alive

    def checkpoint(self) -> None:
        self._control.checkpoint()
        self._alive()

    def sleep(self, seconds) -> None:
        # In pieces, so a long wait is not silent; Pause and Stop act in each piece.
        if not isinstance(seconds, (int, float)) or not seconds > ALIVE_EVERY:
            self._control.sleep(seconds)
            self._alive()
            return
        remaining = float(seconds)
        while remaining > 0:
            piece = min(remaining, ALIVE_EVERY)
            self._control.sleep(piece)
            self._alive()
            remaining -= piece


class _Watcher(threading.Thread):
    """Tells ``on_paused(True|False)`` when the run's control starts and stops being paused.

    While paused, also calls ``alive`` repeatedly: a paused run is waiting in the SDK,
    not in a driver method. ``end`` stops it; a pause still open then is reported ended.
    """

    def __init__(self, control, on_paused, alive=None):
        super().__init__(daemon=True, name="pause-watcher")
        self._control = control
        self._on_paused = on_paused
        self._alive = alive
        self._over = threading.Event()

    def run(self) -> None:
        paused = False
        while not self._over.is_set():
            now = self._control.wait_paused_change(
                paused, _PAUSED_BEAT if paused else None
            )
            if self._over.is_set():
                break
            if now != paused:
                paused = now
                self._on_paused(paused)
            if paused and self._alive is not None:
                self._alive()
        if paused:
            self._on_paused(False)

    def end(self) -> None:
        self._over.set()
        self._control.finish()  # wakes the watcher
        if self.is_alive():
            self.join(2)


class _Worker:
    """What both kinds share: the Channel, hello, ``describe``, ``shutdown``, end of input."""

    kind = ""

    def __init__(self, entry, obj, out, source):
        self._entry = entry
        self._obj = obj
        self._writer = _Writer(out)
        self._channel = Channel(
            source,
            self._writer,
            on_request=self._on_request,
            on_notice=self._on_notice,
            on_close=self._on_close,
            name="worker",
        )
        self._wake = threading.Event()
        self._closed = False
        self._leaving = False  # a ``shutdown`` was asked
        self._handlers = {Describe: self._describe, Shutdown: self._shutdown}
        self._notices = {}
        self._actions: queue.Queue = queue.Queue()
        threading.Thread(target=self._act_loop, daemon=True, name="control").start()

    def serve(self) -> int:
        """Say hello and serve until ``shutdown`` or the end of input; the exit code."""
        self.send(
            Hello(
                protocol=PROTOCOL,
                sdk=__version__,
                kind=self.kind,
                pid=os.getpid(),
                entry=self._entry,
            )
        )
        self._channel.start()
        self._wake.wait()
        if self._leaving:
            return 0
        self._end_of_input()
        return 0

    def send(self, message: Message) -> None:
        try:
            self._channel.send(message)
        except ChannelClosed:
            pass

    # -- plumbing --------------------------------------------------------------------

    def _on_request(self, method, params):
        kind = MESSAGES.get(method)
        handler = self._handlers.get(kind)
        if handler is None:
            raise LookupError(f"no method {method!r}")
        try:
            return handler(kind.from_json(params))
        except BaseException as exc:  # Aborted, and a driver's SystemExit, too
            raise _remote(exc) from None

    def _on_notice(self, method, params) -> None:
        kind = MESSAGES.get(method)
        handler = self._notices.get(kind)
        if handler is not None:
            handler(kind.from_json(params))

    def _on_close(self) -> None:
        self._closed = True
        self._input_closed()
        self._wake.set()

    def _input_closed(self) -> None:
        """The input ended; called on whatever thread saw it, must not block."""

    def _end_of_input(self) -> None:
        """The input ended without ``shutdown``; leave the instrument safe."""

    def _act(self, action) -> None:
        """Do ``action`` on the control thread, in the order notices came."""
        self._actions.put(action)

    def _act_loop(self) -> None:
        while True:
            action = self._actions.get()
            try:
                action()
            except Exception:
                traceback.print_exc()

    def _describe(self, params):
        # the worker runs in the plugin's folder, where strings.toml is
        return translated(block_of(self._entry, self._obj), os.getcwd())

    def _shutdown(self, params):
        self._leaving = True
        self._before_leaving()
        self._writer.after_reply(self._wake.set)
        return {}

    def _before_leaving(self) -> None:
        pass
