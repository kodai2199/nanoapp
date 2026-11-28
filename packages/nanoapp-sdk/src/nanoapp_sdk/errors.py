"""The errors an author can meet. Standard library only."""

from __future__ import annotations


class Aborted(BaseException):
    """Stop was pressed. Raised at the next checkpoint of a run.

    It is not an ordinary error, so ``except Exception`` cannot swallow a Stop.
    A ``finally`` block still runs. Authors neither raise nor catch it.
    """


class LimitError(Exception):
    """A request goes beyond a safety limit.

    Raised at the line that asked, before anything is sent to the instrument.
    """


class DeclarationError(TypeError):
    """An ``@experiment``, ``@driver`` or ``Param`` is written wrongly.

    Raised when the file is loaded. The message names the file, the argument
    and what to write instead.
    """


class ParameterError(ValueError):
    """A parameter value is refused before a run starts. The message names it."""
