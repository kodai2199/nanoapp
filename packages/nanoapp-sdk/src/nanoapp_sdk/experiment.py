"""``@experiment``: a plain function becomes an experiment."""

from __future__ import annotations

import inspect
import linecache
import os
from dataclasses import dataclass, field

from . import kinds as _kinds
from ._text import check_text
from .errors import DeclarationError
from .params import Param


@dataclass(frozen=True)
class Plot:
    """A plot of one column against another, with the options a pair cannot carry.

    ``Plot("vg", "ids", log_y=True)`` is the pair ``("vg", "ids")`` that asks for a log
    axis: ``log_x`` and ``log_y`` (keyword only, ``False`` by default) draw that axis as the
    log of the absolute value, which is how a transfer curve is read. Give it in
    ``@experiment(plots=[...])``, alone or mixed with plain pairs. A column on a log axis
    must hold numbers: emitting text or ``True``/``False`` there fails the run.

    Example:

    >>> from nanoapp_sdk import Plot, experiment
    >>> @experiment(
    ...     name="Gate sweep",
    ...     columns={"vg": "V", "ids": "A"},
    ...     plots=[("vg", "ids"), Plot("vg", "ids", log_y=True)],
    ... )
    ... def gate_sweep(run):
    ...     pass
    >>> gate_sweep.__nanoapp__.plots[1]
    Plot(x='vg', y='ids', log_x=False, log_y=True)
    """

    x: str
    y: str
    log_x: bool = field(default=False, kw_only=True)
    log_y: bool = field(default=False, kw_only=True)


@dataclass(frozen=True)
class Column:
    """A column with a unit and a label people read, in ``@experiment(columns=...)``.

    ``columns={"ids": "A"}`` says only the unit. ``Column("A", label=...)`` also gives
    the column a label, a text or one text per language (``"en"`` required), used to
    name it in tables and plots ("Ids against Vg"); without one the column's id is used.

    Example:

        >>> from nanoapp_sdk import Column, experiment
        >>> @experiment(
        ...     name="Gate sweep",
        ...     columns={"vg": "V", "ids": Column("A", label={"en": "Ids", "it": "Ids"})},
        ... )
        ... def gate_sweep(run):
        ...     pass
        >>> gate_sweep.__nanoapp__.columns
        {'vg': 'V', 'ids': 'A'}
        >>> gate_sweep.__nanoapp__.column_labels
        {'ids': {'en': 'Ids', 'it': 'Ids'}}
    """

    unit: str
    label: str | dict | None = field(default=None, kw_only=True)


@dataclass(frozen=True)
class ExperimentSpec:
    """What ``@experiment`` learned from a function. Stored as ``function.__nanoapp__``."""

    name: str | dict  # a text, or one text per language
    func: object
    roles: tuple  # ((argument name, kind class), ...) in the order of the arguments
    columns: dict  # column name -> unit, in the declared order
    plots: tuple  # (x column, y column) pairs; a Plot where it asks for a log axis
    parameters: (
        tuple  # plain-data parameters (see nanoapp_sdk.params), in argument order
    )
    in_name: tuple = ()  # names of the parameters that go into the run folder's name
    kind: str = "experiment"
    column_labels: dict = field(default_factory=dict)  # column name -> label, if given

    @property
    def log_columns(self) -> frozenset:
        """Names of the columns a plot draws on a log axis."""
        return frozenset(
            column
            for plot in self.plots
            if isinstance(plot, Plot)
            for column, log in ((plot.x, plot.log_x), (plot.y, plot.log_y))
            if log
        )


def experiment(*, name: str, columns: dict, plots=(), in_name=()):
    """Mark a function as an experiment and return it unchanged, with ``__nanoapp__`` set.

    The function's first argument must be called ``run``. Every other argument is either
    an instrument (``gate: kinds.SourceMeter``, no default) or a parameter
    (``step: float = Param(0.5, unit="V")``). ``*args``, ``**kwargs`` and anything else are
    refused.

    ``columns`` maps each value of a point to its unit (``""`` for none) and must not be
    empty. ``plots`` lists the plots drawn live: ``(x, y)`` pairs of declared columns, or
    ``Plot(x, y, log_y=True)`` where a plot asks for a log axis, mixed as you like; an
    entry of three columns is refused with a message saying maps are not drawn yet. The
    column ``elapsed`` is reserved: NanoApp adds the time of each point itself, in
    seconds since the run began, and a column of that name is refused.

    ``in_name`` lists the parameters (``in_name=("vds",)``) whose values go into the name
    of the run's folder; each must be a parameter of the function, and none may be
    listed twice.

    Every mistake raises ``DeclarationError`` when the file is loaded. The message starts
    with the file name and the function's line (``transfer.py:12``), names the argument
    or the column, and says what to write instead. Annotations written as text
    (``from __future__ import annotations``) are understood.

    Example, with everything the window draws from a declaration. This is all the
    window needs: the form, the plots, the progress bar and the log are drawn from it.

    >>> from nanoapp_sdk import Param, Plot, experiment, kinds, testing
    >>> @experiment(
    ...     name="Gate sweep",
    ...     columns={"vg": "V", "ids": "A"},
    ...     plots=[("vg", "ids"), Plot("vg", "ids", log_y=True)],
    ...     in_name=("vds",),
    ... )
    ... def gate_sweep(
    ...     run,
    ...     gate: kinds.SourceMeter,
    ...     drain: kinds.SourceMeter,
    ...     top: float = Param(
    ...         1.0, unit="V", min=0.1, max=5, label="Top gate voltage", help="Where the sweep ends."
    ...     ),
    ...     vds: float = Param(0.1, unit="V", min=-1, max=1, label="Drain voltage"),
    ...     settle: int = Param(2, min=0, label="Checks at the end"),
    ...     way: str = Param("up", choices=["up", "down"], label="Direction"),
    ... ):
    ...     drain.set_voltage(vds)
    ...     for vg in run.sweep(0, top if way == "up" else -top, 0.5):
    ...         gate.set_voltage(vg)
    ...         run.emit(vg=vg, ids=drain.measure_current())
    ...     run.log(f"swept {way} to {top} V")
    ...     for done in range(1, settle + 1):
    ...         run.progress(done, settle)
    >>> gate_sweep.__nanoapp__.name
    'Gate sweep'
    >>> result = testing.run(gate_sweep)
    >>> [point["vg"] for point in result.points]
    [0.0, 0.5, 1.0]
    >>> result.log, result.progress
    (['swept up to 1.0 V'], (2, 2))
    """

    def decorate(func):
        where = _where(func)

        def refuse(message):
            raise DeclarationError(f"{where} {message}")

        try:
            text = check_text(
                name, "the experiment's name", '"Transfer curve"', blank_ok=False
            )
        except DeclarationError as error:
            refuse(str(error))
        if not isinstance(columns, dict) or not columns:
            refuse('columns must be a non-empty dict, for example columns={"v": "V"}')
        units, labels = {}, {}
        for column, unit in columns.items():
            if isinstance(unit, Column):
                unit, label = unit.unit, unit.label
            else:
                label = None
            if not isinstance(column, str) or not isinstance(unit, str):
                refuse(
                    f"column {column!r} needs its unit as text, "
                    f'for example columns={{"{column}": "V"}} ("" for none)'
                )
            if label is not None:
                try:
                    labels[column] = check_text(
                        label, f"the label of column '{column}'", '"Voltage"'
                    )
                except DeclarationError as error:
                    refuse(str(error))
            units[column] = unit
        if "elapsed" in columns:
            refuse(
                "column 'elapsed' is reserved: NanoApp adds the time of each point "
                "itself; choose another name"
            )
        plot_list = []
        for plot in plots:
            if isinstance(plot, Plot):
                pair = (plot.x, plot.y)
                for flag in ("log_x", "log_y"):
                    if not isinstance(getattr(plot, flag), bool):
                        refuse(
                            f"plot {pair!r}: {flag} must be True or False; "
                            f"got {getattr(plot, flag)!r}"
                        )
            elif not isinstance(plot, (list, tuple)):
                refuse(f'plots must be pairs such as ("x", "y"); got {plot!r}')
            else:
                if len(plot) == 3:
                    refuse(
                        f"plot {tuple(plot)!r}: maps are not drawn yet; give two columns"
                    )
                if len(plot) != 2:
                    refuse(f'plots must be pairs such as ("x", "y"); got {plot!r}')
                pair = tuple(plot)
            for column in pair:
                if not isinstance(column, str) or not column:
                    refuse(
                        f"plot {pair!r}: each of the two must be a column name "
                        f"(a non-empty text); got {column!r}"
                    )
                if column not in columns:
                    refuse(
                        f"plot {pair!r} uses '{column}', which is not in columns "
                        f"({', '.join(columns)})"
                    )
            if isinstance(plot, Plot) and (plot.log_x or plot.log_y):
                plot_list.append(plot)
            else:
                plot_list.append(pair)

        arguments = list(inspect.signature(func, eval_str=True).parameters.values())
        if not arguments or arguments[0].name != "run":
            refuse("the first argument must be called 'run': write def f(run, ...)")
        instrument_kinds, parameters = [], []
        for arg in arguments[1:]:
            arg_name, annotation, default = arg.name, arg.annotation, arg.default
            if arg.kind in (arg.VAR_POSITIONAL, arg.VAR_KEYWORD):
                refuse(
                    f"'{arg_name}': *args and **kwargs are not allowed; name each argument"
                )
            if arg.kind is not arg.POSITIONAL_OR_KEYWORD:
                refuse(f"'{arg_name}': write it as an ordinary argument")
            if isinstance(default, Param):
                try:
                    parameters.append(default.describe(arg_name, annotation))
                except DeclarationError as error:
                    refuse(str(error))
            elif isinstance(annotation, type) and issubclass(annotation, _kinds.Kind):
                if default is not arg.empty:
                    refuse(
                        f"'{arg_name}': an instrument has no default; "
                        f"write '{arg_name}: kinds.{annotation.__name__}' alone"
                    )
                if annotation is _kinds.Kind or not annotation.methods:
                    refuse(
                        f"'{arg_name}': {annotation.__name__} is not a usable kind; "
                        "use a kind with methods, such as kinds.SourceMeter"
                    )
                instrument_kinds.append((arg_name, annotation))
            else:
                refuse(
                    f"'{arg_name}': write an instrument as '{arg_name}: kinds.SourceMeter' "
                    f"or a parameter as '{arg_name}: float = Param(0.5, unit=\"V\")'"
                )

        if isinstance(in_name, str) or not isinstance(in_name, (list, tuple)):
            refuse(
                f'in_name must be a tuple of parameter names such as ("vds",); got {in_name!r}'
            )
        listed = []
        for item in in_name:
            names = [p["name"] for p in parameters]
            if item not in names:
                refuse(
                    f"in_name '{item}' is not a parameter of the function "
                    f"(parameters: {', '.join(names) or 'none'})"
                )
            if item in listed:
                refuse(f"in_name lists '{item}' twice")
            listed.append(item)
        func.__nanoapp__ = ExperimentSpec(
            name=text,
            func=func,
            roles=tuple(instrument_kinds),
            columns=units,
            column_labels=labels,
            plots=tuple(plot_list),
            parameters=tuple(parameters),
            in_name=tuple(listed),
        )
        return func

    return decorate


def _where(func) -> str:
    """``file.py:line`` of the ``def`` line (the decorators come before it)."""
    code = func.__code__
    line = code.co_firstlineno
    lines = linecache.getlines(code.co_filename)
    for number in range(line, len(lines) + 1):
        if lines[number - 1].lstrip().startswith(("def ", "async def ")):
            line = number
            break
    return f"{os.path.basename(code.co_filename)}:{line}:"
