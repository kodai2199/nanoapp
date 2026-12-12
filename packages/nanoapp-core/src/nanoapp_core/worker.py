"""Start one worker process, talk to it over its pipes, and notice when it ends."""

import collections
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, fields
from pathlib import Path

from nanoapp_sdk.transport import protocol as _protocol
from nanoapp_sdk.transport.protocol import CallTimeout, Channel, ChannelClosed
from nanoapp_sdk.tooling.manifest import ManifestError, Spec, spec_from_data

from nanoapp_core.plugins import Coded
from nanoapp_core.service import Service

# How long a worker may take to say hello, counted from the spawn: a cold Python on a slow lab PC
# (the first import of a fresh environment, an antivirus scanning it) takes many seconds, and a
# worker that is only slow to start must not be told as lost. Only one that never speaks costs it.
HELLO_TIMEOUT = 60.0
_TAIL_LINES = 20
_DRAIN_WAIT = 2.0  # how long the watcher lets the pipes run dry after the process ended
_REAP_WAIT = 5.0


class WorkerDied(Exception):
    """The process ended; the message carries the exit code and the last stderr lines."""


class WorkerRefused(Exception):
    """The worker cannot be used."""


class WorkerTimeout(Exception):
    """No hello, or no answer, in time."""


def said(error: BaseException) -> str:
    """The sentence of a worker error, as a `plugins.Coded` (a `code` and `facts` for a window to
    word) when the error has them, else its plain text."""
    first = error.args[0] if error.args else None
    return first if isinstance(first, Coded) else str(error)


@dataclass(frozen=True)
class Hello:
    protocol: int
    sdk: str
    kind: str
    pid: int
    entry: str


def worker_command(python: Path, entry: str) -> list[str]:
    """The command line that runs `entry` as a worker in the environment of `python`."""
    return [str(python), "-m", "nanoapp_sdk", "worker", entry]


def _differing_fields(expected: object, found: object) -> list[str]:
    """The fields in which two specs of one class differ; else the whole answer."""
    if type(expected) is type(found):
        return [
            f.name
            for f in fields(expected)
            if getattr(expected, f.name) != getattr(found, f.name)
        ]
    return ["(the whole answer)"]


class WorkerProcess:
    """One worker process and the channel to it.

    Callbacks run on internal threads: `on_notice` on the channel's reader, `on_request` on its
    serving thread, `on_stderr` on the stderr reader and `on_exit` on a watcher, once, after
    the stderr has been drained. Exceptions in them are swallowed.
    """

    def __init__(
        self,
        name: str,
        command: Sequence[str],
        cwd: Path,
        *,
        on_notice: Callable[[str, dict], None] | None = None,
        on_request: Callable[[str, dict], object] | None = None,
        on_exit: Callable[[int | None], None] | None = None,
        on_stderr: Callable[[str], None] | None = None,
    ):
        self.name = name
        self._command = list(command)
        self._cwd = Path(cwd)
        self._on_notice = on_notice
        self._on_request = on_request
        self._on_exit = on_exit
        self._on_stderr = on_stderr
        self._proc: subprocess.Popen[bytes] | None = None
        self._launch_lock = (
            threading.Lock()
        )  # a launch and `refuse_start` never overlap
        self._refused = False
        self._channel: Channel | None = None
        self._hello: Hello | None = None
        self._hello_params: dict | None = None
        self._tail: collections.deque[str] = collections.deque(maxlen=_TAIL_LINES)
        self._tail_lock = threading.Lock()
        self._wake = (
            threading.Event()
        )  # something changed: hello arrived or process ended
        self._channel_closed = threading.Event()
        self._exited = (
            threading.Event()
        )  # set after the stderr drained, just before on_exit
        self._stderr_thread: Service | None = None

    # state

    @property
    def alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    @property
    def pid(self) -> int | None:
        return None if self._proc is None else self._proc.pid

    @property
    def hello(self) -> Hello | None:
        return self._hello

    @property
    def protocol(self) -> int | None:
        """The protocol the worker said it speaks; None before its hello."""
        return None if self._hello is None else self._hello.protocol

    @property
    def exit_code(self) -> int | None:
        return None if self._proc is None else self._proc.poll()

    def stderr_tail(self) -> list[str]:
        """The last 20 lines the worker wrote to stderr."""
        with self._tail_lock:
            return list(self._tail)

    # starting

    def start(self, hello_timeout: float = HELLO_TIMEOUT) -> Hello:
        """Run the command and wait for the worker's hello.

        Raises WorkerDied if the process ends first, WorkerTimeout if no hello comes in time
        (the process is killed) and WorkerRefused for a protocol this core does not speak (the
        process is killed).
        """
        env = dict(os.environ)
        env.pop("VIRTUAL_ENV", None)
        env["PYTHONUTF8"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        extra = {}
        if sys.platform == "win32":
            extra["creationflags"] = subprocess.CREATE_NO_WINDOW
        with self._launch_lock:
            if self._proc is not None:
                raise RuntimeError(f"{self.name}: already started")
            if self._refused:
                raise WorkerDied(
                    Coded(
                        f"{self.name}: not started, it was ended first",
                        "ended-first",
                        name=self.name,
                    )
                )
            try:
                proc = subprocess.Popen(
                    self._command,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    cwd=self._cwd,
                    env=env,
                    **extra,
                )
            except OSError as exc:
                raise WorkerDied(
                    Coded(
                        f"{self.name}: cannot start: {exc}",
                        "cannot-start",
                        name=self.name,
                        detail=str(exc),
                    )
                ) from exc
            self._proc = proc
        assert proc.stdin is not None and proc.stdout is not None
        assert proc.stderr is not None
        self._channel = Channel(
            proc.stdout,
            proc.stdin,
            on_request=self._on_request,
            on_notice=self._notice,
            on_close=self._channel_closed.set,
            name=self.name,
        )
        self._channel.start()
        self._stderr_thread = Service(
            self._read_stderr, proc.stderr, name=f"{self.name}-stderr"
        )
        self._stderr_thread.start()
        Service(self._watch, name=f"{self.name}-watch").start()
        self._await_hello(hello_timeout)
        return self._accept_hello()

    def _await_hello(self, timeout: float) -> None:
        deadline = time.monotonic() + timeout
        while True:
            self._wake.clear()
            if self._hello_params is not None:
                return
            if self._exited.is_set():
                raise WorkerDied(
                    Coded(
                        f"{self.name}: exited before hello (exit code {self.exit_code})"
                        + self._tail_text(),
                        "exited-early",
                        name=self.name,
                        exit_code=self.exit_code,
                        tail=self.stderr_tail(),
                    )
                )
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self.kill()
                raise WorkerTimeout(
                    Coded(
                        f"{self.name}: no hello within {timeout} s" + self._tail_text(),
                        "no-hello",
                        name=self.name,
                        seconds=timeout,
                        tail=self.stderr_tail(),
                    )
                )
            self._wake.wait(remaining)

    def _accept_hello(self) -> Hello:
        params = self._hello_params or {}
        protocol = params.get("protocol")
        if protocol != _protocol.PROTOCOL:
            self.kill()
            raise WorkerRefused(
                Coded(
                    f"{self.name}: speaks protocol {protocol} (SDK {params.get('sdk')}), "
                    f"this app speaks protocol {_protocol.PROTOCOL}: the plugin's "
                    "environment must be rebuilt with the current SDK "
                    "(the app rebuilds it when it prepares the plugin again)",
                    "protocol",
                    name=self.name,
                    found=protocol,
                    sdk=params.get("sdk"),
                    expected=_protocol.PROTOCOL,
                )
            )
        try:
            self._hello = Hello(
                protocol=protocol,
                sdk=str(params["sdk"]),
                kind=str(params["kind"]),
                pid=int(params["pid"]),
                entry=str(params["entry"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            self.kill()
            raise WorkerRefused(
                Coded(
                    f"{self.name}: malformed hello ({exc!r})",
                    "bad-hello",
                    name=self.name,
                    detail=repr(exc),
                )
            ) from exc
        return self._hello

    def check_declared(self, expected: Spec, timeout: float = 10.0) -> None:
        """Ask the worker to `describe` itself and compare with the manifest's `expected`.

        On a difference the process is killed and WorkerRefused raised.
        """
        answer = self.request("describe", timeout=timeout)
        try:
            found: object = spec_from_data(answer)
        except ManifestError:
            found = answer
        if found == expected:
            return
        keys = ", ".join(_differing_fields(expected, found))
        self.kill()
        raise WorkerRefused(
            Coded(
                f"The manifest of {self.name} no longer matches its code (differs in: {keys}); "
                f"run `python -m nanoapp_sdk sync` in {self._cwd}",
                "manifest-differs",
                name=self.name,
                fields=_differing_fields(expected, found),
                folder=str(self._cwd),
            )
        )

    # talking

    def request(
        self,
        method: str,
        /,
        timeout: float | None = 30.0,
        quiet: float | None = None,
        **params: object,
    ) -> object:
        """Call `method` in the worker; see Channel.request for `timeout` and `quiet`.

        A RemoteError passes through. A timeout raises WorkerTimeout and leaves the process
        running; the caller decides whether to kill it.
        """
        channel = self._channel
        if channel is None or not self.alive:
            raise WorkerDied(
                Coded(
                    f"{self.name}: not running (exit code {self.exit_code})"
                    + self._tail_text(),
                    "not-running",
                    name=self.name,
                    exit_code=self.exit_code,
                    tail=self.stderr_tail(),
                )
            )
        try:
            return channel.request(method, timeout=timeout, quiet=quiet, **params)
        except CallTimeout as exc:
            silent = str(exc).startswith("nothing heard")  # see Channel.request
            raise WorkerTimeout(
                Coded(
                    f"{self.name}: {exc}",
                    "call-quiet" if silent else "call-timeout",
                    name=self.name,
                    method=method,
                    seconds=quiet if silent else timeout,
                )
            ) from exc
        except ChannelClosed as exc:
            self._exited.wait(_DRAIN_WAIT + 1.0)
            raise WorkerDied(
                Coded(
                    f"{self.name}: died while waiting for {method!r} "
                    f"(exit code {self.exit_code})" + self._tail_text(),
                    "died-waiting",
                    name=self.name,
                    method=method,
                    exit_code=self.exit_code,
                    tail=self.stderr_tail(),
                )
            ) from exc

    def notify(self, method: str, /, **params: object) -> None:
        """Send a notice; raises WorkerDied if the worker is gone."""
        channel = self._channel
        if channel is None or not self.alive:
            raise WorkerDied(
                Coded(
                    f"{self.name}: not running (exit code {self.exit_code})",
                    "not-running",
                    name=self.name,
                    exit_code=self.exit_code,
                    tail=[],
                )
            )
        try:
            channel.notify(method, **params)
        except ChannelClosed as exc:
            raise WorkerDied(
                Coded(
                    f"{self.name}: not running ({exc})",
                    "not-running",
                    name=self.name,
                    exit_code=self.exit_code,
                    tail=[],
                )
            ) from exc

    # ending

    def stop(self, grace: float = 2.0) -> int | None:
        """Ask the worker to shut down, close its stdin, wait `grace` seconds, then kill."""
        proc = self._proc
        if proc is None:
            return None
        if self._channel is not None and proc.poll() is None:
            try:
                self._channel.request("shutdown", timeout=1.0)
            except Exception:
                pass
            self._channel.close()  # closes the worker's stdin
        try:
            proc.wait(grace)
        except subprocess.TimeoutExpired:
            self.kill()
        self._settle()
        return proc.poll()

    def refuse_start(self) -> None:
        """Make a `start` that has not launched the process yet raise WorkerDied instead.

        `kill` alone does nothing to a process not launched yet, so a caller that ends a
        worker which another thread is about to start calls this first, then `kill`.
        """
        with self._launch_lock:
            self._refused = True

    def kill(self) -> None:
        """Kill the process at once. Safe to repeat, and on a dead or never-started process."""
        proc = self._proc
        if proc is None:
            return
        try:
            # On Windows this ends the launcher that was started; the real worker (its
            # child) ends with it only because the launcher keeps it in a kill-on-close job.
            proc.kill()
        except OSError:
            pass
        try:
            proc.wait(_REAP_WAIT)
        except subprocess.TimeoutExpired:
            pass
        self._settle()

    def _settle(self) -> None:
        """Wait until the watcher has drained the pipes and called `on_exit`."""
        self._exited.wait(_DRAIN_WAIT + _REAP_WAIT)

    # internals

    def _tail_text(self) -> str:
        tail = self.stderr_tail()
        return "\n" + "\n".join(tail) if tail else ""

    def _notice(self, method: str, params: dict) -> None:
        if method == "hello" and self._hello_params is None:
            self._hello_params = params
            self._wake.set()
        elif self._on_notice is not None:
            self._on_notice(method, params)

    def _read_stderr(self, stream) -> None:
        try:
            for raw in iter(stream.readline, b""):
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                with self._tail_lock:
                    self._tail.append(line)
                if self._on_stderr is not None:
                    try:
                        self._on_stderr(line)
                    except Exception:
                        pass
        except OSError, ValueError:
            pass

    def _watch(self) -> None:
        proc = self._proc
        assert proc is not None
        code = proc.wait()
        if self._stderr_thread is not None:
            self._stderr_thread.join(_DRAIN_WAIT)
        self._channel_closed.wait(_DRAIN_WAIT)
        # A grandchild that still holds a pipe would block close(): close only drained ones.
        if self._channel_closed.is_set() and proc.stdout is not None:
            self._close(proc.stdout)
        if self._stderr_thread is not None and not self._stderr_thread.alive:
            if proc.stderr is not None:
                self._close(proc.stderr)
        if proc.stdin is not None:
            self._close(proc.stdin)
        self._exited.set()
        self._wake.set()
        if self._on_exit is not None:
            try:
                self._on_exit(code)
            except Exception:
                pass

    @staticmethod
    def _close(stream) -> None:
        try:
            stream.close()
        except OSError, ValueError:
            pass
