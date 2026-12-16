"""The small drawing beside a heading's fields, or beside the fields with no heading: ``Path`` is
one line of it; ``Heading(drawing=fn)``, ``@experiment(drawing=fn)`` and ``@drawn(heading)`` declare
it, the manifest only says it exists, the worker runs it with the plan. Private but ``Path``, ``drawn``."""

from __future__ import annotations

import math
import sys
import threading

from nanoapp_sdk._text import plain
from nanoapp_sdk.declare._signature import takes_form
from nanoapp_sdk.declare.params import Heading
from nanoapp_sdk.errors import DeclarationError

__all__ = ["Path", "drawn"]

DRAWING_LIMIT = 1.0  # seconds one drawing may take
MAX_PATHS = 8
MAX_LEVELS = 10_000


class Path:
    """One line of a drawing: ``Path(levels, dashed=False)``, ``dashed`` for a way back or a guide.

    A drawing returns up to 8 paths of up to 10 000 levels; the app draws them small, the levels
    evenly spaced, in its own colours.

    Example:

        >>> from nanoapp_sdk import Path
        >>> Path([0.0, 1.0, 0.0], dashed=True).levels
        [0.0, 1.0, 0.0]
    """

    __slots__ = ("levels", "dashed")

    def __init__(self, levels, dashed: bool = False):
        self.levels = levels
        self.dashed = dashed

    def __repr__(self):
        return f"Path({self.levels!r}, dashed={self.dashed!r})"


def drawn(heading):
    """In a class: ``@drawn(heading)`` makes the method ``def path(self)`` the drawing beside
    that ``Heading`` of the class (written before it); it returns a list of ``Path``.

    Example:

        >>> from nanoapp_sdk import Experiment, Heading, Param, Path, drawn, experiment
        >>> @experiment(name="Ramp", columns={"x": "V"})
        ... class Ramp(Experiment):
        ...     top: float = Param(1.0)
        ...     sweep = Heading("Sweep", [top])
        ...     @drawn(sweep)
        ...     def ramp(self):
        ...         return [Path([0, self.top])]
        ...     def measure(self, run): ...
        >>> Ramp.__nanoapp__.spec.parameters[0].drawing
        True
    """
    if not isinstance(heading, Heading):
        raise DeclarationError(
            "drawn needs a Heading of the class, written before the method: "
            f'reference = Heading("Reference"), then @drawn(reference); got {heading!r}'
        )

    def mark(method):
        method._nanoapp_drawn = heading
        return method

    return mark


def collect(items, given, refuse) -> dict:
    """``{heading text: function}`` of the drawings declared: on a ``Heading`` of a parameter
    (``items`` are ``(name, annotation, default)``), and ``given``, ``[(heading, function)]``
    from a class. ``refuse(message)`` when a function is not one of the form or a heading has
    two."""
    found = []
    for item in (i for i in items if isinstance(i, tuple)):
        heading = getattr(item[2], "heading", None)
        if getattr(heading, "drawing", None) is not None:
            found.append((heading, heading.drawing))
    drawings: dict = {}
    for heading, func in [*found, *given]:
        name = plain(heading.text)
        if not takes_form(func):
            refuse(
                f"the drawing of heading '{name}' must be a function of one argument, form"
            )
        if drawings.setdefault(name, func) is not func:
            refuse(
                f"heading '{name}' has two drawings (drawing= and @drawn, or two functions)"
            )
    return drawings


def run_drawings(decl, form, entry: str) -> dict:
    """``{heading text or "": [{"levels": [...], "dashed": bool}, ...]}`` for the drawings of
    ``decl``, ``""`` being the one beside the fields with no heading.

    A drawing that raises, takes longer than ``DRAWING_LIMIT`` or returns another shape has no
    entry; one line on stderr names ``entry`` (the plugin) and why. The form works on.
    """
    shown = {}
    todo = [*decl.drawings.items(), *([("", decl.drawing)] if decl.drawing else [])]
    for name, func in todo:
        try:
            paths = _paths(_call_within(func, form, DRAWING_LIMIT))
        except Exception as error:  # the author's, and ours about its shape
            what = f"heading '{name}'" if name else "the form"
            print(f"{entry}: no drawing beside {what}: {error!r}", file=sys.stderr)
            continue
        if paths:
            shown[name] = paths
    return shown


def _call_within(func, form, limit: float):
    """``func(form)``, on a thread of its own left to finish when it takes over ``limit`` s."""
    done: list = []

    def work():
        try:
            done.append((func(form), None))
        except BaseException as error:  # the author's
            done.append((None, error))

    thread = threading.Thread(target=work, daemon=True, name="drawing")
    thread.start()
    thread.join(limit)
    if not done:
        raise TimeoutError(f"it took longer than {limit:g} s")
    value, error = done[0]
    if error is not None:
        raise error
    return value


def _paths(returned) -> list:
    """The checked paths as plain data, or ``ValueError``."""
    if not isinstance(returned, (list, tuple)) or len(returned) > MAX_PATHS:
        raise ValueError(f"a drawing returns a list of at most {MAX_PATHS} Path")
    paths = []
    for path in returned:
        levels = getattr(path, "levels", None)
        ok = isinstance(path, Path) and isinstance(levels, (list, tuple))
        if not ok or len(levels) > MAX_LEVELS or not isinstance(path.dashed, bool):
            raise ValueError(
                f"{path!r:.60}: Path(levels, dashed) with at most {MAX_LEVELS} levels"
            )
        if not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
            for v in levels
        ):
            raise ValueError("every level of a Path must be a finite number")
        paths.append({"levels": [float(v) for v in levels], "dashed": path.dashed})
    return paths
