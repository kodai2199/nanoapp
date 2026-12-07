"""``@analysis``: a plain function that reads finished runs becomes an analysis."""

from __future__ import annotations

import inspect
import json
import math
from dataclasses import dataclass, field

from ._text import check_text
from .errors import DeclarationError, ParameterError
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

__all__ = ["AnalysisSpec", "InputRun", "Runs", "Segment", "analysis"]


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
    def roles(self) -> tuple:
        """An analysis has no instruments; the form and the engine ask all the same."""
        return ()

    @property
    def confirm(self):
        """An analysis has no ``confirm``; the form asks all the same."""
        return None

    @property
    def log_columns(self) -> frozenset:
        """Names of the columns a plot draws on a log axis (see ``log_columns_of``)."""
        return log_columns_of(self.plots)


_SAME = (
    1e-9  # relative: steps and spreads below this part of a column's range are noise
)


class Segment:
    """One sweep direction of a run, from ``InputRun.segments``.

    ``direction`` is ``"forward"`` (the swept column rises) or ``"backward"``; ``cycle`` counts
    the forward segments from 1, a backward one taking the cycle of the forward before it (1 when
    it comes first). ``seg["vg"]`` is the slice of any input column; ``start`` and ``stop`` are
    its indices in the run (``stop`` excluded), segments of a run not overlapping.
    """

    def __init__(self, run, direction, cycle, start, stop):
        self._run = run
        self.direction = direction
        self.cycle = cycle
        self.start = start
        self.stop = stop

    def __getitem__(self, column):
        return self._run[column][self.start : self.stop]

    def has(self, column) -> bool:
        """Whether the run has this (optional) column."""
        return self._run.has(column)

    def __len__(self) -> int:
        return self.stop - self.start

    def __repr__(self):
        return (
            f"Segment({self.direction!r}, cycle={self.cycle}, "
            f"start={self.start}, stop={self.stop})"
        )


class InputRun:
    """One input run of an analysis, as the function receives it; authors do not build it.

    ``r["vg"]`` is the column the person chose for the analysis's ``vg``, a list of floats in SI
    units; ``r.has("vds")`` tells whether an optional column came. ``r.name``, ``r.id``,
    ``r.sample``, ``r.parameters`` (name -> value) and ``r.units`` (analysis column -> SI unit)
    describe the run. ``r.value("vds")`` is one number for a quantity the run holds (see
    ``value``), ``r.segments("vg")`` cuts it at the turns of a swept column.

    Example:
        >>> from nanoapp_sdk.analysis import InputRun
        >>> r = InputRun("1", "Sweep", None, {"vds": 0.1}, {"vg": "V"},
        ...              {"vg": [0.0, 1.0, 2.0, 1.0, 0.0]})
        >>> [(s.direction, s.cycle, s["vg"]) for s in r.segments("vg")]
        [('forward', 1, [0.0, 1.0, 2.0]), ('backward', 1, [1.0, 0.0])]
        >>> r.value("vds"), r.value("vg")
        (0.1, None)
    """

    def __init__(self, id, name, sample, parameters, units, columns):
        self.id = id
        self.name = name
        self.sample = sample
        self.parameters = dict(parameters)
        self.units = dict(units)
        self._columns = columns

    def __getitem__(self, column) -> list:
        try:
            return self._columns[column]
        except KeyError:
            raise KeyError(self._missing(column)) from None

    def _missing(self, column) -> str:
        have = ", ".join(self._columns)
        return f"run '{self.name}' has no column '{column}'; it has: {have}"

    def has(self, column) -> bool:
        """Whether this run has the column (an optional one may be missing)."""
        return column in self._columns

    def __len__(self) -> int:
        return len(next(iter(self._columns.values()), ()))

    def value(self, quantity):
        """The run's single value of ``quantity``, or None.

        The column of that name if all its values are equal (within 1e-9 of their scale), else
        the run's parameter of that name, else None.
        """
        values = [v for v in self._columns.get(quantity) or () if math.isfinite(v)]
        if values:  # a gap (NaN) is no value
            low, high = min(values), max(values)
            if high - low <= _SAME * max(abs(low), abs(high)):
                return values[0]
        return self.parameters.get(quantity)

    def segments(self, column) -> list:
        """The run cut where ``column`` changes direction: a list of ``Segment``.

        A step smaller than 1e-9 of the column's range is no step, so a point repeated at the
        turn makes no segment. A run that goes one way is one segment ("forward" if it is flat).
        A turn point belongs to the segment it ends; the segment after starts at the next point.
        """
        values = self[column]
        if not values:
            return []
        known = [v for v in values if math.isfinite(v)]  # a gap (NaN) turns nothing
        floor = _SAME * (max(known) - min(known)) if known else 0.0
        cuts, direction = [0], []  # start index of each segment; the sign of each
        sign = 0
        before = None
        for index, here in enumerate(values):
            if not math.isfinite(here):
                continue
            last, before = before, here
            if last is None:
                continue
            step = here - last
            if abs(step) <= floor:
                continue
            now = 1 if step > 0 else -1
            if sign == 0:
                direction.append(now)
            elif now != sign:
                cuts.append(index)
                direction.append(now)
            sign = now
        if not direction:
            direction.append(1)
        found, cycle = [], 0
        stops = cuts[1:] + [len(values)]
        for start, stop, now in zip(cuts, stops, direction):
            if now > 0:
                cycle += 1
            found.append(
                Segment(
                    self,
                    "forward" if now > 0 else "backward",
                    max(cycle, 1),
                    start,
                    stop,
                )
            )
        return found


def _numbers(values, where):
    """``values`` as a list of floats; null reads as NaN."""
    try:
        return [float("nan") if v is None else float(v) for v in values]
    except (TypeError, ValueError):
        raise ParameterError(f"{where}: the values must be numbers") from None


def input_sets(runs: Runs, inputs) -> list:
    """The ``[(fields, [InputRun])]`` of the ``inputs`` of ``start`` (see ``_protocol``).

    The runs are split by their ``fields`` (the values of the analysis's sample fields for
    the run's sample), sets in first-seen order and runs in the order given: the analysis
    is called once per set. Refused with ``ParameterError``: inputs not a list, an input
    without ``columns`` or ``fields``, a run without a needed column, columns of different
    lengths, or a number of runs outside ``Runs(min=, max=)`` (counted per set; when the
    runs hold several sets the message names the samples).
    """
    if not isinstance(inputs, list):
        raise ParameterError("the request needs 'inputs': the list of runs to read")
    found = []
    for item in inputs:
        if not isinstance(item, dict) or not isinstance(item.get("columns"), dict):
            raise ParameterError("each input must be an object with 'columns'")
        if not isinstance(item.get("fields"), dict):
            raise ParameterError(
                "each input must be an object with 'fields': the values of the "
                "analysis's sample fields for the run's sample ({} when it has none)"
            )
        name = item.get("name")
        given = item["columns"]
        columns = {}
        for column, unit in runs.columns.items():
            if column in given:
                columns[column] = _numbers(
                    given[column], f"run '{name}', column '{column}'"
                )
            elif column not in runs.optional:
                raise ParameterError(
                    f"run '{name}' has no column for '{column}' "
                    f"({unit or 'no unit'}): the column is needed"
                )
        if len({len(values) for values in columns.values()}) > 1:
            raise ParameterError(f"run '{name}': its columns differ in length")
        found.append(
            (
                item["fields"],
                InputRun(
                    item.get("id"),
                    name,
                    item.get("sample"),
                    item.get("parameters") or {},
                    item.get("units") or {},
                    columns,
                ),
            )
        )
    sets: dict = {}
    for fields, run in found:
        key = json.dumps(fields, sort_keys=True, default=str)
        sets.setdefault(key, (fields, []))[1].append(run)
    _check_counts(runs, list(sets.values()), len(found))
    return [(dict(fields), members) for fields, members in sets.values()]


def _who(members) -> tuple:
    """``(sample text, verb, own)`` for the runs of one set of sample fields."""
    samples = []
    for run in members:
        if run.sample and run.sample not in samples:
            samples.append(run.sample)
    if not samples:
        return "the runs with no sample", "have", "the same"
    if len(samples) == 1:
        return f"sample {samples[0]}", "has", "its own"
    return f"samples {', '.join(samples)}", "have", "the same"


def _check_counts(runs: Runs, sets: list, count: int) -> None:
    """Refuse a number of runs outside ``Runs(min, max)``: of all (one set) or of each set."""
    if len(sets) <= 1:
        if count < runs.min:
            raise ParameterError(
                f"{count} run{'' if count == 1 else 's'} given; "
                f"the analysis needs at least {runs.min}"
            )
        if runs.max is not None and count > runs.max:
            raise ParameterError(
                f"{count} runs given; the analysis takes at most {runs.max}"
            )
        return
    fields = ", ".join(sorted({name for fields, _ in sets for name in fields}))
    fields = fields.replace("_", " ")
    problems = []
    for _, members in sets:
        number = len(members)
        who, verb, own = _who(members)
        if number < runs.min:
            need = f"at least {runs.min}"
        elif runs.max is not None and number > runs.max:
            need = f"at most {runs.max}"
        else:
            continue
        problems.append(
            f"{who} {verb} {number} run{'' if number == 1 else 's'} with {own} "
            f"{fields}; this analysis needs {need} runs with the same values"
        )
    if problems:
        raise ParameterError("; ".join(problems))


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
