"""The `run` object an experiment receives, and the shared execution of a run."""

import math
import threading
import traceback
from collections.abc import Callable, Iterator
from typing import Any, Protocol

from .errors import Aborted, error_payload
from .spec import ExperimentSpec


class Sink(Protocol):
    """Where a run's output goes: the worker's batcher, or a plain list in tests."""

    def point(self, row: dict) -> None: ...

    def progress(self, done: int, total: int) -> None: ...

    def log(self, message: str) -> None: ...


class Run:
    """Passed to the experiment as its first argument. Each method here is an abort checkpoint."""

    def __init__(
        self, sink: Sink, abort: threading.Event, abort_after_points: int | None = None
    ) -> None:
        self._sink = sink
        self._abort = abort
        self._abort_after = abort_after_points
        self._points = 0

    def check(self) -> None:
        """Raise `Aborted` if an abort was requested."""
        if self._abort.is_set():
            raise Aborted()

    def sweep(self, start: float, stop: float, step: float) -> Iterator[float]:
        """Yield `start` to `stop` inclusive, in either direction, reporting progress."""
        step = abs(float(step))
        if step == 0:
            raise ValueError("sweep step must not be zero")
        span = abs(stop - start)
        total = int(math.floor(span / step + 1e-6)) + 1
        direction = 1.0 if stop >= start else -1.0
        for i in range(total):
            self.check()
            value = start + direction * step * i
            if i == total - 1 and abs(value - stop) < step * 1e-6:
                value = stop
            self._sink.progress(i, total)
            yield value
        self._sink.progress(total, total)

    def emit(self, **columns: Any) -> None:
        """Record one data point."""
        self.check()
        self._sink.point(dict(columns))
        self._points += 1
        if self._abort_after is not None and self._points >= self._abort_after:
            self._abort.set()  # takes effect at the next checkpoint

    def sleep(self, seconds: float) -> None:
        """Wait, waking early (and raising `Aborted`) if an abort arrives."""
        self.check()
        if seconds > 0:
            self._abort.wait(seconds)
        self.check()

    def log(self, message: object) -> None:
        self._sink.log(str(message))


def execute(
    spec: ExperimentSpec, run: Run, proxies: dict[str, Any], params: dict
) -> tuple[str, dict | None]:
    """Run the author's function and map its outcome to a state and an error payload."""
    try:
        spec.func(run, **proxies, **params)
    except Aborted:
        return "aborted", None
    except Exception as exc:
        return "failed", error_payload(exc)
    except BaseException:
        return "failed", {
            "type": "BaseException",
            "message": "run ended abnormally",
            "traceback": traceback.format_exc(),
        }
    return "done", None


def proxy_for(role_cls: type, invoke: Callable[[str, list], Any], run: Run) -> Any:
    return role_cls.proxy_class(invoke, run.check)
