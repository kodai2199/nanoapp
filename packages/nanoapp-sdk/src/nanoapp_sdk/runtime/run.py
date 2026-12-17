"""The ``run`` object an experiment receives as its first argument."""

from __future__ import annotations

import time
from decimal import Decimal, InvalidOperation


class Run:
    """What an experiment may ask of its run. Every call is a checkpoint.

    Built by the engine with a ``Control``, the declared columns and a sink: an object
    with ``point(dict)``, ``progress(done, total)`` and ``log(text)``.
    """

    def __init__(self, control, columns, sink, stop_after=None, log_columns=()):
        self._control = control
        self._columns = dict(columns)
        self._sink = sink
        self._log_columns = frozenset(log_columns)
        self._stop_after = stop_after
        self._count = 0
        self._began = time.monotonic()

    def elapsed(self) -> float:
        """Seconds since the run began: the clock of every point's ``elapsed``.

        Example:

            >>> from nanoapp_sdk import experiment, testing

            >>> @experiment(name="Clock", columns={"x": ""})
            ... def clock(run):
            ...     run.emit(x=run.elapsed())
            >>> testing.start(clock).wait().points[0]["x"] < 1
            True
        """
        return time.monotonic() - self._began

    def emit(self, **values) -> None:
        """Record one point. Only emitted points are data.

        The names must be exactly the declared columns: a missing or unknown one raises
        ``ValueError`` naming it and listing the declared columns. A value must be a
        number, text, True or False; anything else raises ``TypeError`` naming the column.
        With ``stop_after=N``, Stop is requested once the N-th point is recorded.

        Example:

            >>> from nanoapp_sdk import experiment, testing

            >>> @experiment(name="Pair", columns={"x": "V", "y": "A"})
            ... def pair(run):
            ...     run.emit(x=1.0, y=2e-6)
            >>> testing.start(pair).wait().points
            [{'x': 1.0, 'y': 2e-06}]
            >>> @experiment(name="Short", columns={"x": "V", "y": "A"})
            ... def short(run):
            ...     run.emit(x=1.0)
            >>> testing.start(short).wait().error.type
            'ValueError'
        """
        self._control.checkpoint()
        declared = ", ".join(self._columns)
        for column in values:
            if column not in self._columns:
                raise ValueError(
                    f"unknown column '{column}'; the declared columns are: {declared}"
                )
        for column in self._columns:
            if column not in values:
                raise ValueError(
                    f"column '{column}' is missing; the declared columns are: {declared}"
                )
        for column, value in values.items():
            if not isinstance(value, (int, float, str)):  # bool is an int
                raise TypeError(
                    f"column '{column}' must be a number, text, True or False; "
                    f"got {type(value).__name__}"
                )
        for column in self._log_columns:
            if isinstance(values[column], (str, bool)):
                raise TypeError(
                    f"column '{column}' is drawn on a log axis, so it must be a number; "
                    f"got {values[column]!r}"
                )
        self._sink.point(
            {column: values[column] for column in self._columns},
            self.elapsed(),
        )
        self._count += 1
        if self._stop_after is not None and self._count >= self._stop_after:
            self._control.request_stop()

    def sweep(self, start, stop, step):
        """Give the values from ``start`` to ``stop``, both ends included.

        Either direction; the sign of ``step`` is ignored and zero is a ``ValueError``.
        Values are computed in decimal, so ``sweep(0, 0.3, 0.1)`` gives 0.0, 0.1, 0.2, 0.3.
        If the steps do not land on ``stop``, a last shorter step does. Every value is a
        float. Progress is reported as ``(values finished, values in all)``: after each
        turn of the loop. A step of zero is refused at the call, before the loop starts.

        Example:

            >>> from nanoapp_sdk import experiment, testing

            >>> @experiment(name="Ramp", columns={"x": "V"})
            ... def ramp(run):
            ...     for x in run.sweep(0, 0.3, 0.1):
            ...         run.emit(x=x)
            >>> [point["x"] for point in testing.start(ramp).wait().points]
            [0.0, 0.1, 0.2, 0.3]
        """
        self._control.checkpoint()
        values = _sweep_values(start, stop, step)
        return self._walk(values)

    def _walk(self, values):
        total = len(values)
        for done, value in enumerate(values, start=1):
            self._control.checkpoint()
            yield value
            self._sink.progress(done, total)

    def sleep(self, seconds) -> None:
        """Wait. Stop cuts the wait short; Pause stops its clock.

        Example:

            >>> from nanoapp_sdk import experiment, testing

            >>> @experiment(name="Settle", columns={"n": ""})
            ... def settle(run):
            ...     run.sleep(0)
            ...     run.emit(n=1)
            >>> testing.start(settle).wait().state
            'done'
        """
        self._control.sleep(seconds)

    def progress(self, done, total) -> None:
        """Report progress for a loop that does not use ``sweep``.

        Example:

            >>> from nanoapp_sdk import experiment, testing

            >>> @experiment(name="Count", columns={"n": ""})
            ... def count(run):
            ...     run.progress(3, 10)
            >>> testing.start(count).wait().progress
            (3, 10)
        """
        self._control.checkpoint()
        self._sink.progress(done, total)

    def log(self, message) -> None:
        """Add a line to the run log.

        Example:

            >>> from nanoapp_sdk import experiment, testing

            >>> @experiment(name="Talk", columns={"n": ""})
            ... def talk(run):
            ...     run.log("warming up")
            >>> testing.start(talk).wait().log
            ['warming up']
        """
        self._control.checkpoint()
        self._sink.log(str(message))

    def check(self) -> None:
        """A checkpoint and nothing else.

        Example:

            >>> from nanoapp_sdk import experiment, testing

            >>> @experiment(name="Spin", columns={"n": ""})
            ... def spin(run):
            ...     run.emit(n=0)
            ...     run.check()
            ...     run.log("never reached")
            >>> result = testing.start(spin, stop_after=1).wait()
            >>> result.state, result.log
            ('stopped', [])
        """
        self._control.checkpoint()


def _decimal(value, what):
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValueError(f"sweep: {what} must be a number; got {value!r}") from None
    if not number.is_finite():
        raise ValueError(f"sweep: {what} must be a finite number; got {value!r}")
    return number


def _sweep_values(start, stop, step):
    """The values of a sweep, both ends included, as floats."""
    first, last = _decimal(start, "start"), _decimal(stop, "stop")
    size = abs(_decimal(step, "step"))
    if size == 0:
        raise ValueError("sweep: step must not be zero")
    direction = 1 if last >= first else -1
    count = int(abs(last - first) // size)
    values = [first + direction * size * i for i in range(count + 1)]
    if values[-1] != last:
        values.append(last)
    return [float(v) for v in values]
