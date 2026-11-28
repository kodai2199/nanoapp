"""``@experiment``: a plain function becomes an experiment."""

from __future__ import annotations

import inspect
import linecache
import os
from dataclasses import dataclass

from . import roles as _roles
from .errors import DeclarationError
from .params import Param


@dataclass(frozen=True)
class ExperimentSpec:
    """What ``@experiment`` learned from a function. Stored as ``function.__nanoapp__``."""

    name: str
    func: object
    roles: tuple  # ((argument name, role class), ...) in the order of the arguments
    columns: dict  # column name -> unit, in the declared order
    plots: tuple  # ((x column, y column), ...)
    parameters: (
        tuple  # plain-data parameters (see nanoapp_sdk.params), in argument order
    )
    in_name: tuple = ()  # names of the parameters that go into the run folder's name
    kind: str = "experiment"


def experiment(*, name: str, columns: dict, plots=(), in_name=()):
    """Mark a function as an experiment and return it unchanged, with ``__nanoapp__`` set.

    The function's first argument must be called ``run``. Every other argument is either
    an instrument (``gate: roles.SourceMeter``, no default) or a parameter
    (``step: float = Param(0.5, unit="V")``). ``*args``, ``**kwargs`` and anything else are
    refused.

    ``columns`` maps each value of a point to its unit (``""`` when it has none) and must
    not be empty. ``plots`` is a list of ``(x, y)`` pairs of declared columns; an entry of
    three columns is refused with a message saying that maps are not drawn yet. The
    column ``elapsed`` is reserved: NanoApp adds the time of each point itself, in seconds
    since the run began, so a column of that name is refused.

    ``in_name`` lists the parameters (``in_name=("vds",)``) whose values go into the name
    of the run's folder; each must be a parameter of the function, and none may be
    listed twice.

    Every mistake raises ``DeclarationError`` when the file is loaded. The message starts
    with the file name and the function's line (``transfer.py:12``), names the argument
    or the column, and says what to write instead. Annotations written as text
    (``from __future__ import annotations``) are understood.

    Example:

        >>> from nanoapp_sdk import Param, experiment, roles, testing
        >>> @experiment(name="Gate sweep", columns={"vg": "V", "i": "A"}, plots=[("vg", "i")])
        ... def gate_sweep(run, gate: roles.SourceMeter, top: float = Param(1.0, unit="V")):
        ...     for vg in run.sweep(0, top, 0.5):
        ...         gate.set_voltage(vg)
        ...         run.emit(vg=vg, i=gate.measure_current())
        >>> gate_sweep.__nanoapp__.name
        'Gate sweep'
        >>> [point["vg"] for point in testing.run(gate_sweep).points]
        [0.0, 0.5, 1.0]
    """

    def decorate(func):
        where = _where(func)

        def refuse(message):
            raise DeclarationError(f"{where} {message}")

        if not isinstance(name, str) or not name.strip():
            refuse('the experiment needs a name, for example name="Transfer curve"')
        if not isinstance(columns, dict) or not columns:
            refuse('columns must be a non-empty dict, for example columns={"v": "V"}')
        for column, unit in columns.items():
            if not isinstance(column, str) or not isinstance(unit, str):
                refuse(
                    f"column {column!r} needs its unit as text, "
                    f'for example columns={{"{column}": "V"}} ("" for none)'
                )
        if "elapsed" in columns:
            refuse(
                "column 'elapsed' is reserved: NanoApp adds the time of each point "
                "itself; choose another name"
            )
        plot_list = []
        for plot in plots:
            if not isinstance(plot, (list, tuple)):
                refuse(f'plots must be pairs such as ("x", "y"); got {plot!r}')
            if len(plot) == 3:
                refuse(
                    f"plot {tuple(plot)!r}: maps are not drawn yet; give two columns"
                )
            if len(plot) != 2:
                refuse(f'plots must be pairs such as ("x", "y"); got {plot!r}')
            for column in plot:
                if column not in columns:
                    refuse(
                        f"plot {tuple(plot)!r} uses '{column}', which is not in columns "
                        f"({', '.join(columns)})"
                    )
            plot_list.append(tuple(plot))

        arguments = list(inspect.signature(func, eval_str=True).parameters.values())
        if not arguments or arguments[0].name != "run":
            refuse("the first argument must be called 'run': write def f(run, ...)")
        instrument_roles, parameters = [], []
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
            elif isinstance(annotation, type) and issubclass(annotation, _roles.Role):
                if default is not arg.empty:
                    refuse(
                        f"'{arg_name}': an instrument has no default; "
                        f"write '{arg_name}: roles.{annotation.__name__}' alone"
                    )
                if annotation is _roles.Role or not annotation.methods:
                    refuse(
                        f"'{arg_name}': {annotation.__name__} is not a usable role; "
                        "use a role with methods, such as roles.SourceMeter"
                    )
                instrument_roles.append((arg_name, annotation))
            else:
                refuse(
                    f"'{arg_name}': write an instrument as '{arg_name}: roles.SourceMeter' "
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
            name=name,
            func=func,
            roles=tuple(instrument_roles),
            columns=dict(columns),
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
