"""One worker subprocess and its JSON-lines protocol, with threads and queues only."""

import json
import queue
import subprocess
import threading
from collections import deque
from collections.abc import Callable
from typing import Any


class WorkerDied(Exception):
    """The worker process exited or its pipe broke."""


class WorkerTimeout(TimeoutError):
    """No reply arrived in time."""


class WorkerError(Exception):
    """The worker answered a request with an error."""

    def __init__(self, error: dict):
        super().__init__(f"{error.get('type')}: {error.get('message')}")
        self.error = error


class _Pending:
    def __init__(self) -> None:
        self.event = threading.Event()
        self.message: dict | None = None


class WorkerProcess:
    """Spawns the process, reads its stdout and stderr on threads, matches replies by id.

    Notifications are passed to `on_notification` on the reader thread (keep it quick). Requests
    from the worker are queued and served one at a time on a handler thread by `on_request`, so the
    reader never blocks. `on_exit(worker)` runs on the reader thread when stdout closes.
    """

    def __init__(
        self,
        name: str,
        argv: list[str],
        cwd: str,
        env: dict[str, str],
        events: "queue.Queue[tuple[str, dict]]",
        on_notification: Callable[["WorkerProcess", str, dict], None] | None = None,
        on_request: Callable[["WorkerProcess", str, dict], Any] | None = None,
        on_exit: Callable[["WorkerProcess"], None] | None = None,
    ):
        self.name = name
        self.hello: dict | None = None
        self.exit_code: int | None = None
        self._events = events
        self._on_notification = on_notification
        self._on_request = on_request
        self._on_exit = on_exit
        self._lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._pending: dict[int, _Pending] = {}
        self._next_id = 0
        self._dead = threading.Event()
        self._hello = threading.Event()
        self._stderr_tail: deque[str] = deque(maxlen=20)
        self._requests: queue.Queue[tuple[int, str, dict] | None] = queue.Queue()
        self._proc = subprocess.Popen(
            argv,
            cwd=cwd,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self._threads = [
            threading.Thread(
                target=self._read_stdout, name=f"{name}-stdout", daemon=True
            ),
            threading.Thread(
                target=self._read_stderr, name=f"{name}-stderr", daemon=True
            ),
        ]
        if on_request is not None:
            self._threads.append(
                threading.Thread(
                    target=self._serve_requests, name=f"{name}-handler", daemon=True
                )
            )
        for thread in self._threads:
            thread.start()

    @property
    def alive(self) -> bool:
        return not self._dead.is_set()

    def wait_hello(self, timeout: float) -> dict:
        """Block until the worker's hello arrives; raises WorkerDied or WorkerTimeout."""
        deadline_hit = not self._hello.wait(timeout)
        if self.hello is None:
            if deadline_hit:
                raise WorkerTimeout(f"{self.name}: no hello within {timeout} s")
            raise WorkerDied(self._startup_failure())
        return self.hello

    def _startup_failure(self) -> str:
        """Why the worker never said hello: its exit code and the last lines of its stderr."""
        try:
            code = self._proc.wait(2)
        except subprocess.TimeoutExpired:
            code = None
        self._threads[1].join(2)  # the stderr reader, so the tail is complete
        tail = "".join(f"\n  {line}" for line in self._stderr_tail)
        return f"{self.name}: exited before hello (exit code {code}){tail}"

    def notify(self, method: str, params: dict | None = None) -> None:
        self._send({"method": method, "params": params or {}})

    def request(
        self, method: str, params: dict | None = None, timeout: float = 30.0
    ) -> Any:
        """Blocking request. Raises WorkerError, WorkerDied or WorkerTimeout."""
        pending = _Pending()
        with self._lock:
            if self._dead.is_set():
                raise WorkerDied(f"{self.name}: not running")
            self._next_id += 1
            request_id = self._next_id
            self._pending[request_id] = pending
        try:
            self._send({"id": request_id, "method": method, "params": params or {}})
            if not pending.event.wait(timeout):
                raise WorkerTimeout(
                    f"{self.name}: no reply to {method} within {timeout} s"
                )
        finally:
            with self._lock:
                self._pending.pop(request_id, None)
        if pending.message is None:
            raise WorkerDied(f"{self.name}: exited during {method}")
        if "error" in pending.message:
            raise WorkerError(pending.message["error"])
        return pending.message.get("result")

    def kill(self) -> None:
        try:
            self._proc.kill()
        except OSError:
            pass

    def stop(self, timeout: float = 2.0) -> None:
        """Ask the worker to shut down, kill it if it does not, then join every thread."""
        if self.alive:
            try:
                self.request("shutdown", timeout=timeout)
            except WorkerError, WorkerDied, WorkerTimeout:
                pass
        self.reap(timeout)

    def reap(self, timeout: float = 2.0) -> None:
        """Make sure the process is gone, then join the threads and close the pipes."""
        try:
            self._proc.stdin.close()  # a worker also exits when its stdin closes
        except OSError, ValueError:
            pass
        try:
            self._proc.wait(timeout)
        except subprocess.TimeoutExpired:
            self._proc.kill()
            self._proc.wait()
        self._requests.put(None)
        for thread in self._threads:
            thread.join(timeout)
        if not any(thread.is_alive() for thread in self._threads):
            for stream in (self._proc.stdout, self._proc.stderr):
                stream.close()

    def _send(self, message: dict) -> None:
        data = json.dumps(message).encode("utf-8") + b"\n"
        with self._write_lock:
            try:
                self._proc.stdin.write(data)
                self._proc.stdin.flush()
            except (OSError, ValueError) as exc:
                raise WorkerDied(f"{self.name}: pipe closed") from exc

    def _read_stdout(self) -> None:
        try:
            for raw in iter(self._proc.stdout.readline, b""):
                try:
                    message = json.loads(raw)
                except ValueError:
                    self._log(f"protocol: malformed line {raw[:200]!r}")
                    continue
                self._dispatch(message)
        finally:
            with self._lock:
                self._dead.set()
                pending, self._pending = list(self._pending.values()), {}
            for item in pending:
                item.event.set()  # message stays None: WorkerDied
            self._hello.set()
            self._requests.put(None)
            try:
                self.exit_code = self._proc.wait(2)
            except subprocess.TimeoutExpired:
                self.exit_code = None
            if self._on_exit is not None:
                self._on_exit(self)

    def _dispatch(self, message: dict) -> None:
        method = message.get("method")
        if method is None:
            with self._lock:
                pending = self._pending.pop(message.get("id"), None)
            if pending is not None:
                pending.message = message
                pending.event.set()
        elif "id" in message:
            self._requests.put((message["id"], method, message.get("params") or {}))
        elif method == "hello":
            self.hello = message.get("params") or {}
            self._hello.set()
        elif self._on_notification is not None:
            self._on_notification(self, method, message.get("params") or {})

    def _read_stderr(self) -> None:
        for raw in iter(self._proc.stderr.readline, b""):
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            self._stderr_tail.append(line)
            self._log(line)

    def _log(self, line: str) -> None:
        self._events.put(("log", {"worker": self.name, "line": line}))

    def _serve_requests(self) -> None:
        while True:
            item = self._requests.get()
            if item is None:
                return
            if self._dead.is_set():
                continue  # the requester is gone; do not touch instruments on its behalf
            request_id, method, params = item
            try:
                reply = {
                    "id": request_id,
                    "result": self._on_request(self, method, params),
                }
            except WorkerError as exc:
                reply = {"id": request_id, "error": exc.error}
            except Exception as exc:
                error = {
                    "type": type(exc).__name__,
                    "message": str(exc),
                    "traceback": "",
                }
                reply = {"id": request_id, "error": error}
            try:
                self._send(reply)
            except WorkerDied:
                pass
