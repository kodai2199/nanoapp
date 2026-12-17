"""The errors an author can meet. Standard library only."""

from __future__ import annotations


class Aborted(BaseException):
    """Stop was pressed. Raised at the next checkpoint of a run.

    It is not an ordinary error, so ``except Exception`` cannot swallow a Stop.
    A ``finally`` block still runs. Authors neither raise nor catch it.

    Example:

        >>> from nanoapp_sdk import Aborted
        >>> try:
        ...     raise Aborted()
        ... except Exception:
        ...     print("swallowed")
        ... except BaseException as stop:
        ...     print("an except Exception does not catch it:", type(stop).__name__)
        an except Exception does not catch it: Aborted
    """


class LimitError(Exception):
    """A request goes beyond a safety limit.

    Raised at the line that asked, before anything is sent to the instrument.

    Example:

        >>> from nanoapp_sdk import experiment, kinds, testing
        >>> @experiment(name="Too high", columns={"v": "V"})
        ... def too_high(run, out: kinds.SourceMeter):
        ...     out.set_voltage(30.0)
        >>> result = testing.start(too_high, limits={"max_voltage": 20.0}).wait()
        >>> result.state, result.error.type
        ('failed', 'LimitError')
    """


class OutputOff(Exception):
    """A driver found that a channel's output was switched off during a run.

    ``raise OutputOff(channel)``; the run fails with "The <role>'s output was switched
    off during the run" and every channel is walked to zero as on any error.

    Example:

        >>> from nanoapp_sdk import OutputOff
        >>> str(OutputOff("a"))
        'a'
    """


class DeclarationError(TypeError):
    """An ``@experiment``, ``@driver`` or ``Param`` is written wrongly.

    Raised when the file is loaded. The message names the file, the argument
    and what to write instead.

    Example:

        >>> from nanoapp_sdk import DeclarationError, experiment
        >>> try:
        ...     @experiment(name="Empty", columns={})
        ...     def empty(run):
        ...         pass
        ... except DeclarationError:
        ...     print("refused: an experiment needs at least one column")
        refused: an experiment needs at least one column
    """


class ParameterError(ValueError):
    """A parameter value is refused before a run starts. The message names it.

    Example:

        >>> from nanoapp_sdk import Param, ParameterError, experiment, testing
        >>> @experiment(name="Line", columns={"x": ""})
        ... def line(run, step: float = Param(0.5)):
        ...     run.emit(x=step)
        >>> try:
        ...     testing.start(line, params={"step": "fast"}).wait()
        ... except ParameterError:
        ...     print("refused before the run started")
        refused before the run started
    """
