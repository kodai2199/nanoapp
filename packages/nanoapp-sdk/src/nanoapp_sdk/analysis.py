"""``@analysis``: a plain function that reads finished runs becomes an analysis."""

from __future__ import annotations

import inspect
from dataclasses import dataclass, field

from ._text import check_text
from .errors import DeclarationError
from .experiment import (
    _check_columns,
    _check_in_name,
    _check_plots,
    _check_when_values,
    _role,
    _takes_form,
    _unreadable,
    _where,
    log_columns_of,
)
from .params import Param, _check_folding, _check_when

__all__ = ["AnalysisSpec", "Runs", "analysis"]


class Runs:
    """The runs an analysis reads: ``runs=Runs(vg="V", ids="A", vds=("V", None))``.

    ``Runs(min=1, max=None, **columns)``: each keyword names an input column and
    gives its unit (``"V"``; ``""`` for none), or ``(unit, None)`` when the column
    may be missing from a run. ``min`` and ``max`` bound how many runs a person
    picks (``max=None`` no upper bound). Refused: no columns, a unit that is not
    text, ``min`` below 1, ``max`` below ``min``.

    Example:

    >>> from nanoapp_sdk import Runs
    >>> runs = Runs(vg="V", ids="A", vds=("V", None), min=1)
    >>> runs.columns, runs.optional
    ({'vg': 'V', 'ids': 'A', 'vds': 'V'}, ('vds',))
    >>> runs
    Runs(vg='V', ids='A', vds=('V', None), min=1)
    """

    def __init__(self, min=1, max=None, **columns):
        if not columns:
            raise DeclarationError(
                'Runs needs at least one column: write Runs(vg="V", ids="A")'
            )
        units, optional = {}, []
        for name, unit in columns.items():
            if isinstance(unit, tuple) and len(unit) == 2 and unit[1] is None:
                unit = unit[0]
                optional.append(name)
            if not isinstance(unit, str):
                raise DeclarationError(
                    f"Runs column '{name}' needs a unit as text, for example "
                    f'{name}="V" ("" for none), or ("V", None) when optional; '
                    f"got {columns[name]!r}"
                )
            units[name] = unit
        if isinstance(min, bool) or not isinstance(min, int) or min < 1:
            raise DeclarationError(
                f"Runs min must be a whole number, 1 or more; got {min!r}"
            )
        if max is not None and (isinstance(max, bool) or not isinstance(max, int)):
            raise DeclarationError(
                f"Runs max must be a whole number or None; got {max!r}"
            )
        if max is not None and max < min:
            raise DeclarationError(
                f"Runs min {min} is above max {max}; write min <= max"
            )
        self.min, self.max = min, max
        self.columns = units
        self.optional = tuple(optional)

    def __repr__(self):
        shown = [
            f"{name}={(unit, None)!r}" if name in self.optional else f"{name}={unit!r}"
            for name, unit in self.columns.items()
        ]
        shown.append(f"min={self.min!r}")
        if self.max is not None:
            shown.append(f"max={self.max!r}")
        return f"Runs({', '.join(shown)})"


@dataclass(frozen=True)
class AnalysisSpec:
    """What ``@analysis`` learned from the function. Stored as ``function.__nanoapp__``."""

    name: str | dict  # text, or one text per language
    func: object
    runs_argument: str  # the argument that carries the input runs
    runs: Runs
    columns: dict  # column name -> unit, in declared order (empty with a layout)
    plots: tuple  # (x, y) pairs; Plot or Map where a plot asks for one
    parameters: (
        tuple  # plain-data parameters (see nanoapp_sdk.params), in argument order
    )
    in_name: tuple = ()  # parameter names that go into the result folder's name
    kind: str = "analysis"
    column_labels: dict = field(default_factory=dict)  # column name -> label, if given
    check: object = None  # check(form), if given
    layout: object = None  # layout(form), if given: it returns the columns and plots

    @property
    def log_columns(self) -> frozenset:
        """Names of the columns a plot draws on a log axis (see ``log_columns_of``)."""
        return log_columns_of(self.plots)


class _NotAnArgument(Exception):
    """Raised by the refusal handed to ``_role``: the argument is no instrument."""


def _refuse_role(message):
    raise _NotAnArgument(message)


def analysis(
    *,
    name: str,
    columns: dict | None = None,
    plots=(),
    in_name=(),
    check=None,
    layout=None,
):
    """Mark a function as an analysis and leave it unchanged, ``__nanoapp__`` set.

    Like ``@experiment``, but the inputs are finished runs, not instruments: the
    first argument is ``run`` (to emit result rows), then exactly one argument with
    a ``Runs(...)`` default (any name) and ``Param`` fields. An instrument argument
    is refused. ``columns``, ``plots``, ``in_name``, ``check`` and ``layout`` mean
    what they mean for ``@experiment``; the columns are those of the result.

    A field named ``channel_length``, ``channel_width`` or ``oxide_capacitance``
    takes its ``Param`` from ``nanoapp_sdk.device``; ``Param(None)`` with an
    annotation such as ``float | None`` is an optional field.

    Every mistake raises ``DeclarationError`` when the file is loaded, with the
    file name and line.

    Example:

    >>> from nanoapp_sdk import Param, Runs, analysis
    >>> @analysis(
    ...     name="Peak",
    ...     columns={"run": "", "peak": "A"},
    ... )
    ... def peak(run, runs=Runs(vg="V", ids="A"), top: int = Param(1, min=1)):
    ...     pass
    >>> peak.__nanoapp__.kind, peak.__nanoapp__.runs_argument
    ('analysis', 'runs')
    """

    def decorate(func):
        where = _where(func)

        def refuse(message):
            raise DeclarationError(f"{where} {message}")

        try:
            text = check_text(
                name, "the analysis's name", '"Threshold voltage"', blank_ok=False
            )
        except DeclarationError as error:
            refuse(str(error))
        for option, given in (("check", check), ("layout", layout)):
            if given is not None and not _takes_form(given):
                refuse(
                    f"{option} must be a function of one argument, the form: "
                    f"write 'def {option}(form): ...'; got {given!r}"
                )
        if columns is not None and layout is not None:
            refuse("give columns={...} or layout=..., not both")
        if columns is None and layout is None:
            refuse(
                "give columns={...} or layout=...; an analysis needs one of them, "
                'for example columns={"vth": "V"}'
            )
        if layout is not None:
            if plots:
                refuse(
                    "plots must be empty with layout=...: layout returns the "
                    "plots, write Layout(columns, plots=[...])"
                )
            units, labels, plot_list = {}, {}, []
        else:
            units, labels = _check_columns(columns, refuse)
            plot_list = _check_plots(plots, units, refuse)

        try:
            arguments = list(inspect.signature(func, eval_str=True).parameters.values())
        except (
            Exception
        ) as error:  # NameError, SyntaxError...: an annotation is not readable
            refuse(_unreadable(func, error))
        if not arguments or arguments[0].name != "run":
            refuse("the first argument must be called 'run': write def f(run, ...)")
        runs_argument, runs, parameters = None, None, []
        for arg in arguments[1:]:
            arg_name, annotation, default = arg.name, arg.annotation, arg.default
            if arg.kind in (arg.VAR_POSITIONAL, arg.VAR_KEYWORD):
                refuse(
                    f"'{arg_name}': *args and **kwargs are not allowed; name each argument"
                )
            if arg.kind is not arg.POSITIONAL_OR_KEYWORD:
                refuse(f"'{arg_name}': write it as an ordinary argument")
            if arg_name == "field":
                refuse(
                    "'field': a name taken by Form.field(name); "
                    "call the parameter something else"
                )
            if isinstance(default, Runs):
                if runs is not None:
                    refuse(
                        f"'{arg_name}': a second Runs(...); an analysis reads one "
                        f"set of runs, already in '{runs_argument}'"
                    )
                runs_argument, runs = arg_name, default
                continue
            if isinstance(default, Param):
                wanted = default._device
                if wanted is not None and wanted != arg_name:
                    refuse(
                        f"'{arg_name}': a device field is known by its argument "
                        f"name; call this argument '{wanted}'"
                    )
                try:
                    parameters.append(default.describe(arg_name, annotation))
                except DeclarationError as error:
                    refuse(str(error))
                continue
            try:
                role = _role(
                    arg_name,
                    annotation,
                    default,
                    arg.empty,
                    _refuse_role,
                    func.__globals__,
                )
            except _NotAnArgument:
                role = True
            if role is not None:
                refuse(
                    f"'{arg_name}': an analysis has no instruments; it reads "
                    f'finished runs: write \'{arg_name}=Runs(vg="V", ids="A")\' '
                    "for the input"
                )
            refuse(
                f"'{arg_name}': write it as '{arg_name}=Runs(vg=\"V\")' for the "
                f"input runs, or '{arg_name}: float = Param(0.5, unit=\"V\")'"
            )
        if runs is None:
            refuse(
                "an analysis needs one argument with a Runs(...) default for its "
                'input runs: write def f(run, runs=Runs(vg="V", ids="A"), ...)'
            )

        try:
            parameters = _check_when(parameters, where.rstrip(":"))
        except DeclarationError as error:
            refuse(str(error).removeprefix(where.rstrip(":") + ": "))
        _check_when_values(parameters, refuse)
        try:
            _check_folding(parameters, where.rstrip(":"))
        except DeclarationError as error:
            refuse(str(error).removeprefix(where.rstrip(":") + ": "))
        listed = _check_in_name(in_name, parameters, refuse)
        func.__nanoapp__ = AnalysisSpec(
            name=text,
            func=func,
            runs_argument=runs_argument,
            runs=runs,
            columns=units,
            column_labels=labels,
            plots=tuple(plot_list),
            parameters=tuple(parameters),
            in_name=tuple(listed),
            check=check,
            layout=layout,
        )
        return func

    return decorate
