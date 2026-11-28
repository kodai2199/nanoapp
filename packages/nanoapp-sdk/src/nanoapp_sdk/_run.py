"""The ``run`` object an experiment receives as its first argument."""

from __future__ import annotations


class Run:
    """What an experiment may ask of its run. Every call is a checkpoint.

    Built by the engine with a ``Control``, the declared columns and a sink: an object
    with ``point(dict)``, ``progress(done, total)`` and ``log(text)``.
    """

    def __init__(self, control, columns, sink, stop_after=None):
        raise NotImplementedError

    def emit(self, **values) -> None:
        """Record one point. Only emitted points are data.

        The names must be exactly the declared columns: a missing or unknown one raises
        ``ValueError`` naming it and listing the declared columns. A value must be a
        number, text, True or False; anything else raises ``TypeError`` naming the column.
        With ``stop_after=N``, Stop is requested once the N-th point is recorded.
        """
        raise NotImplementedError

    def sweep(self, start, stop, step):
        """Give the values from ``start`` to ``stop``, both ends included.

        Either direction; the sign of ``step`` is ignored and zero is a ``ValueError``.
        Values are computed in decimal, so ``sweep(0, 0.3, 0.1)`` gives 0.0, 0.1, 0.2, 0.3.
        If the steps do not land on ``stop``, a last shorter step does. Every value is a
        float. Progress is reported as ``(values finished, values in all)``: after each
        turn of the loop.
        """
        raise NotImplementedError

    def sleep(self, seconds) -> None:
        """Wait. Stop cuts the wait short; Pause stops its clock."""
        raise NotImplementedError

    def progress(self, done, total) -> None:
        """Report progress for a loop that does not use ``sweep``."""
        raise NotImplementedError

    def log(self, message) -> None:
        """Add a line to the run log."""
        raise NotImplementedError

    def check(self) -> None:
        """A checkpoint and nothing else."""
        raise NotImplementedError
