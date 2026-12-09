"""``@experiment``: a plain function becomes an experiment."""

from __future__ import annotations

import inspect
import linecache
import math
import os
import types
import typing
from dataclasses import dataclass, field

from . import kinds as _kinds
from ._text import check_text
from .errors import DeclarationError
from .params import Param, Settings, _check_folding, _check_when

__all__ = [
    "Column",
    "ExperimentSpec",
    "Layout",
    "LayoutError",
    "Map",
    "Plot",
    "Role",
    "RoleSpec",
    "Roles",
    "experiment",
]

_SCALES = ("linear", "log", "symmetric")


def _freeze(value):
    """``value`` with dicts and lists made hashable, for the ``__hash__`` of data classes."""
    if isinstance(value, dict):
        return frozenset((key, _freeze(item)) for key, item in value.items())
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    return value


_ENDINGS = ("zero", "keep")


class LayoutError(DeclarationError):
    """A ``Layout`` that cannot be used: the same refusals as ``@experiment`` gives.

    The message is the one the decorator would give, without the ``file.py:line:`` start.

    Example:

        >>> from nanoapp_sdk import Layout, LayoutError
        >>> try:
        ...     Layout({"x": "V"}, plots=[("x", "y")]).check()
        ... except LayoutError as error:
        ...     print(error)
        plot ('x', 'y') uses 'y', which is not in columns (x)
    """


@dataclass(frozen=True, repr=False)
class Plot:
    """A plot of one column against another, with the options a pair cannot carry.

    ``Plot("vg", "ids", log_y=True)`` is the pair ``("vg", "ids")`` that asks for a log
    axis: ``log_x`` and ``log_y`` (keyword only, ``False`` by default) draw that axis as the
    log of the absolute value, which is how a transfer curve is read. Give it in
    ``@experiment(plots=[...])``, alone or mixed with plain pairs. A column on a log axis
    must hold numbers: emitting text or ``True``/``False`` there fails the run.

    ``y`` may also be a list of distinct columns (``Plot("vg", ["X", "Y"])``): several
    curves on one plot, with a legend. ``by`` (keyword only) names a column and draws one
    curve of ``y`` for each value of it (``Plot("bias", "I", by="gate")``, a family of
    curves); it cannot go with a list ``y``, and it is neither ``x`` nor ``y``.
    ``directions`` (keyword only, ``False`` by default) asks for one curve per sweep
    direction, drawn apart.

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
    >>> Plot("vg", ["X", "Y"]), Plot("bias", "I", by="gate")
    (Plot(x='vg', y=('X', 'Y'), log_x=False, log_y=False), Plot(x='bias', y='I', log_x=False, log_y=False, by='gate'))
    """

    x: str
    y: str | tuple
    log_x: bool = field(default=False, kw_only=True)
    log_y: bool = field(default=False, kw_only=True)
    by: str | None = field(default=None, kw_only=True)
    directions: bool = field(default=False, kw_only=True)

    def __post_init__(self):
        if isinstance(self.y, list):
            object.__setattr__(self, "y", tuple(self.y))

    def __repr__(self):
        text = (
            f"Plot(x={self.x!r}, y={self.y!r}, log_x={self.log_x!r}, "
            f"log_y={self.log_y!r}"
        )
        if self.by is not None:
            text += f", by={self.by!r}"
        if self.directions:
            text += ", directions=True"
        return text + ")"


@dataclass(frozen=True)
class Map:
    """A map: the value ``z`` drawn as a coloured cell at each ``(x, y)``.

    ``Map(x, y, z)`` names three distinct columns. ``xs`` and ``ys`` (keyword only) are the
    values of the grid, in the order the axes show them: left out, the grid is built from
    the points as they arrive. A cell stays empty until its point comes, in any order.
    ``scale`` is ``"linear"``, ``"log"`` or ``"symmetric"`` (around zero, for signed
    values such as X, Y or a phase). ``label`` is a text or one text per language.

    Example:

    >>> from nanoapp_sdk import Map, experiment
    >>> @experiment(
    ...     name="Map",
    ...     columns={"vg": "V", "bias": "V", "r": "Ohm"},
    ...     plots=[Map("vg", "bias", "r", xs=[0, 1], ys=[0, 0.5], scale="log")],
    ... )
    ... def demo(run):
    ...     pass
    >>> demo.__nanoapp__.plots[0].scale
    'log'
    """

    x: str
    y: str
    z: str
    xs: tuple | None = field(default=None, kw_only=True)
    ys: tuple | None = field(default=None, kw_only=True)
    scale: str = field(default="linear", kw_only=True)
    label: str | dict | None = field(default=None, kw_only=True)

    def __post_init__(self):
        for key in ("xs", "ys"):
            if isinstance(getattr(self, key), list):
                object.__setattr__(self, key, tuple(getattr(self, key)))

    def __hash__(self):  # ``label`` may be a dict, which the generated hash cannot take
        return hash(
            (self.x, self.y, self.z, self.xs, self.ys, self.scale, _freeze(self.label))
        )


class _Options:
    """What ``Role`` and ``Roles`` share: the options of an instrument argument."""

    def __init__(self, *, each=None, at_end=None, label=None, help=None):
        self.each, self.at_end, self.label, self.help = each, at_end, label, help


class Role(_Options):
    """Options of one instrument argument: ``gate: kinds.SourceMeter = Role(...)``.

    ``Role(*, each=None, at_end=None, label=None, help=None)``. As the default of
    ``meter: kinds.SourceMeter | None`` it makes the role optional, with these options;
    on a required role (``gate: kinds.SourceMeter = Role(at_end=("keep",))``) it stays
    required. ``each`` is a ``Settings`` subclass: the settings the picked channel
    carries. ``at_end`` is a non-empty tuple of ``"zero"`` and ``"keep"``, the endings the
    run may give it, a part of the kind's own and the first the default; left out, the
    kind's own. ``label`` and ``help`` are texts for the form.

    Example:

    >>> from nanoapp_sdk import Role, experiment, kinds
    >>> @experiment(name="Gate", columns={"v": "V"})
    ... def gate(run, out: kinds.SourceMeter | None = Role(at_end=("keep",))):
    ...     pass
    >>> role = gate.__nanoapp__.roles[0]
    >>> role.shape, role.at_end
    ('optional', ('keep',))
    """

    def __repr__(self):
        return f"Role(each={self.each!r}, at_end={self.at_end!r})"


class Roles(_Options):
    """Options of a list of instruments: ``sources: list[DCSource] = Roles(max=6)``.

    ``Roles(*, min=0, max=None, each=None, at_end=None, label=None, help=None)``: as
    ``Role``, and ``min`` and ``max`` bound how many channels the run picks (``max=None``
    is no upper bound; ``0 <= min <= max``). The experiment gets a list, in the order
    picked. A list argument must have this default.

    Example:

    >>> from nanoapp_sdk import Roles, experiment, kinds
    >>> @experiment(name="Many", columns={"v": "V"})
    ... def many(run, outs: list[kinds.SourceMeter] = Roles(min=1, max=4)):
    ...     pass
    >>> role = many.__nanoapp__.roles[0]
    >>> role.shape, role.min, role.max
    ('list', 1, 4)
    """

    def __init__(
        self, *, min=0, max=None, each=None, at_end=None, label=None, help=None
    ):
        super().__init__(each=each, at_end=at_end, label=label, help=help)
        self.min, self.max = min, max

    def __repr__(self):
        return f"Roles(min={self.min!r}, max={self.max!r})"


@dataclass(frozen=True, eq=False)
class RoleSpec:
    """One instrument argument of an experiment, as ``@experiment`` read it.

    ``shape`` is ``"one"`` (required, one channel), ``"optional"`` or ``"list"``; ``min``
    and ``max`` bound a list (a list's ``max`` is ``None`` for no bound, and they stay
    ``0`` and ``None`` for the other shapes). ``settings`` holds the plain-data
    parameters of ``each`` (``()`` for none), ``at_end`` the endings the run may give
    (never empty). It unpacks and compares as ``(name, kind)``, as the roles were before.

    Example:

    >>> from nanoapp_sdk import experiment, kinds
    >>> @experiment(name="One", columns={"v": "V"})
    ... def one(run, gate: kinds.SourceMeter):
    ...     pass
    >>> name, kind = one.__nanoapp__.roles[0]
    >>> name, kind.__name__
    ('gate', 'SourceMeter')
    """

    name: str
    kind: type
    shape: str = "one"
    min: int = 0
    max: int | None = None
    settings: tuple = ()
    at_end: tuple = ()
    label: str | dict | None = None
    help: str | dict | None = None

    def __iter__(self):
        yield self.name
        yield self.kind

    def __len__(self):
        return 2

    def __getitem__(self, index):
        return (self.name, self.kind)[index]

    def __eq__(self, other):
        if isinstance(other, RoleSpec):
            return all(
                getattr(self, f) == getattr(other, f) for f in self.__dataclass_fields__
            )
        if isinstance(
            other, tuple
        ):  # the pair of roles before shapes: a "one" role only
            return self.shape == "one" and (self.name, self.kind) == other
        return NotImplemented

    def __hash__(self):
        return hash((self.name, self.kind))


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

    def __hash__(self):  # ``label`` may be a dict
        return hash((self.unit, _freeze(self.label)))


@dataclass(frozen=True)
class ExperimentSpec:
    """What ``@experiment`` learned from a function. Stored as ``function.__nanoapp__``."""

    name: str | dict  # a text, or one text per language
    func: object
    roles: (
        tuple  # a RoleSpec for each instrument argument, in the order of the arguments
    )
    columns: dict  # column name -> unit, in the declared order (empty with a layout)
    plots: tuple  # (x, y) pairs; a Plot or a Map where it asks for more
    parameters: (
        tuple  # plain-data parameters (see nanoapp_sdk.params), in argument order
    )
    in_name: tuple = ()  # names of the parameters that go into the run folder's name
    kind: str = "experiment"
    column_labels: dict = field(default_factory=dict)  # column name -> label, if given
    check: object = None  # check(form), if given
    layout: object = None  # layout(form), if given: it returns the columns and plots
    confirm: object = None  # confirm(form), if given
    analyses: tuple = ()  # names of the analyses this experiment suggests

    @property
    def log_columns(self) -> frozenset:
        """Names of the columns a plot draws on a log axis (see ``log_columns_of``)."""
        return log_columns_of(self.plots)


def log_columns_of(plots) -> frozenset:
    """Names of the columns ``plots`` draw on a log axis, which must hold numbers.

    The x and every y of a ``Plot`` with ``log_x`` or ``log_y`` (all curves of a list
    y), and the z of a ``Map(scale="log")``. A ``"symmetric"`` map is left out: it
    accepts negative values, which a log axis could not show, so they are not an error.
    """
    names = set()
    for plot in plots:
        if isinstance(plot, Plot):
            if plot.log_x:
                names.add(plot.x)
            if plot.log_y:
                names.update(plot.y if isinstance(plot.y, tuple) else (plot.y,))
        elif isinstance(plot, Map) and plot.scale == "log":
            names.add(plot.z)
    return frozenset(name for name in names if isinstance(name, str))


@dataclass(frozen=True)
class Layout:
    """What ``layout(form)`` returns: the columns and the plots of a run.

    ``Layout(columns, plots=())`` holds what ``@experiment(columns=..., plots=...)``
    takes, in the same forms. ``check()`` applies the decorator's own rules and returns
    a normalised layout, or raises ``LayoutError`` with the decorator's message (minus
    the file and line). ``elapsed`` stays reserved.

    The normalised layout has the shapes ``@experiment`` stores: ``columns`` maps each
    name to its unit (text), or to ``Column(unit, label=...)`` when it has a label (the
    label checked); ``plots`` is a tuple of ``(x, y)`` tuples for plain pairs and of
    ``Plot`` and ``Map`` objects for the rest (a ``Plot`` without options becomes a
    pair). Checking it again gives an equal layout. A layout can be hashed.

    Example:

    >>> from nanoapp_sdk import Layout, Plot
    >>> Layout({"gate": "V", "x": "V"}, plots=[Plot("gate", ["x"])]).check().plots
    (Plot(x='gate', y=('x',), log_x=False, log_y=False),)
    """

    columns: dict
    plots: object = ()

    def __hash__(self):  # ``columns`` is a dict and ``plots`` often a list
        return hash((_freeze(self.columns), _freeze(self.plots)))

    def check(self) -> "Layout":
        """Return the normalised layout when columns and plots are right, else ``LayoutError``."""

        def refuse(message):
            raise LayoutError(message)

        units, labels = _check_columns(self.columns, refuse)
        plots = _check_plots(self.plots, units, refuse)
        columns = {
            name: Column(unit, label=labels[name]) if name in labels else unit
            for name, unit in units.items()
        }
        return Layout(columns, tuple(plots))


def experiment(
    *,
    name: str,
    columns: dict | None = None,
    plots=(),
    in_name=(),
    check=None,
    layout=None,
    confirm=None,
    analyses=(),
):
    """Mark a function as an experiment and return it unchanged, with ``__nanoapp__`` set.

    The function's first argument must be called ``run``. Every other argument is either
    an instrument (``gate: kinds.SourceMeter``, no default) or a parameter
    (``step: float = Param(0.5, unit="V")``). ``*args``, ``**kwargs`` and anything else are
    refused. An instrument may be optional (``meter: kinds.Voltmeter | None = None``; the
    function gets ``None`` when none is picked) or a list (``sources: list[DCSource] =
    Roles(max=6)``; the function gets a list, in the order picked). ``Role(...)`` and
    ``Roles(...)`` as the default carry the role's options: ``each`` (a ``Settings`` class
    every picked channel carries), ``at_end`` (``"zero"`` and ``"keep"``, as the kind
    allows), ``label``, ``help`` and, for a list, ``min`` and ``max``.

    ``columns`` maps each value of a point to its unit (``""`` for none) and must not be
    empty. ``plots`` lists the plots drawn live: ``(x, y)`` pairs of declared columns, or
    ``Plot(x, y, log_y=True)`` where a plot asks for a log axis, several curves
    (``Plot(x, [y1, y2])``) or a family (``Plot(x, y, by=z)``), or ``Map(x, y, z)``,
    mixed as you like; a bare entry of three columns is refused, saying to write ``Map``.
    The column ``elapsed`` is reserved: NanoApp adds the time of each point itself, in
    seconds since the run began, and a column of that name is refused. Instead of
    ``columns`` and ``plots`` you may give ``layout`` (never both): a function of the
    form that returns a ``Layout`` with the columns and plots for these parameters and
    roles. ``check`` (the form's own problems) and ``confirm`` (the summary shown before
    the start) are functions of the form too.

    ``in_name`` lists the parameters (``in_name=("vds",)``) whose values go into the name
    of the run's folder; each must be a parameter of the function (not a ``File``), and
    none may be listed twice. A ``when`` of a parameter must name another parameter, and
    its values must fit that parameter.

    ``analyses`` lists the names of the analyses this experiment suggests
    (``analyses=("Threshold voltage",)``); the app offers them for its runs.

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
        for option, given in (
            ("check", check),
            ("layout", layout),
            ("confirm", confirm),
        ):
            if given is not None and not _takes_form(given):
                refuse(
                    f"{option} must be a function of one argument, the form: "
                    f"write 'def {option}(form): ...'; got {given!r}"
                )
        if columns is not None and layout is not None:
            refuse("give columns={...} or layout=..., not both")
        if columns is None and layout is None:
            refuse(
                "give columns={...} or layout=...; the experiment needs one of them "
                'for example columns={"v": "V"}'
            )
        if layout is not None:
            if plots:
                refuse(
                    "plots must be empty with layout=...: the layout returns the "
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
        roles, parameters = [], []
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
                    "'field': this name is taken by Form.field(name); "
                    "call the parameter or instrument something else"
                )
            if isinstance(default, Param):
                try:
                    parameters.append(default.describe(arg_name, annotation))
                except DeclarationError as error:
                    refuse(str(error))
                continue
            role = _role(
                arg_name, annotation, default, arg.empty, refuse, func.__globals__
            )
            if role is None:
                refuse(
                    f"'{arg_name}': write an instrument as '{arg_name}: kinds.SourceMeter' "
                    f"or a parameter as '{arg_name}: float = Param(0.5, unit=\"V\")'"
                )
            roles.append(role)

        try:
            parameters = _check_when(parameters, where.rstrip(":"))
        except DeclarationError as error:
            refuse(str(error).removeprefix(where.rstrip(":") + ": "))
        _check_when_values(parameters, refuse)

        try:
            _check_folding(
                [*parameters, *(s for role in roles for s in role.settings)],
                where.rstrip(":"),
            )
        except DeclarationError as error:
            refuse(str(error).removeprefix(where.rstrip(":") + ": "))
        listed = _check_in_name(in_name, parameters, refuse)
        listed_analyses = _check_analyses(analyses, refuse)
        func.__nanoapp__ = ExperimentSpec(
            name=text,
            func=func,
            roles=tuple(roles),
            columns=units,
            column_labels=labels,
            plots=tuple(plot_list),
            parameters=tuple(parameters),
            in_name=tuple(listed),
            check=check,
            layout=layout,
            confirm=confirm,
            analyses=tuple(listed_analyses),
        )
        return func

    return decorate


def _check_in_name(in_name, parameters, refuse) -> list:
    """The ``in_name`` parameter names, right, or ``refuse(message)``."""
    if isinstance(in_name, str) or not isinstance(in_name, (list, tuple)):
        refuse(
            f'in_name must be a tuple of parameter names such as ("vds",); got {in_name!r}'
        )
    listed = []
    types_of = {p["name"]: p["type"] for p in parameters}
    for item in in_name:
        names = list(types_of)
        if item not in types_of:
            refuse(
                f"in_name '{item}' is not a parameter of the function "
                f"(parameters: {', '.join(names) or 'none'})"
            )
        if types_of[item] == "file":
            refuse(
                f"in_name '{item}' is a File, which cannot go into a folder's "
                "name; name a number, text or yes/no parameter"
            )
        if item in listed:
            refuse(f"in_name lists '{item}' twice")
        listed.append(item)
    return listed


def _check_analyses(analyses, refuse) -> list:
    """The analysis names ``analyses`` lists, right, or ``refuse(message)``."""
    if isinstance(analyses, str) or not isinstance(analyses, (list, tuple)):
        refuse(
            f'analyses must be a tuple of analysis names such as ("Threshold voltage",); got {analyses!r}'
        )
    listed = []
    for item in analyses:
        if not isinstance(item, str) or not item.strip():
            refuse(f"analyses must list analysis names (non-empty texts); got {item!r}")
        if item in listed:
            refuse(f"analyses lists '{item}' twice")
        listed.append(item)
    return listed


def _takes_form(func) -> bool:
    """True when ``func`` can be called with the form as its one positional argument."""
    if not callable(func):
        return False
    try:
        inspect.signature(func).bind(None)
    except TypeError:
        return False
    except ValueError:  # a signature that cannot be read: take it on trust
        pass
    return True


def _check_columns(columns, refuse) -> tuple:
    """``(units, labels)`` of a columns dict, or ``refuse(message)``."""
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
    return units, labels


def _check_plots(plots, columns, refuse) -> list:
    """The plots of ``plots`` as stored (pairs, ``Plot``, ``Map``), or ``refuse(message)``."""
    if isinstance(plots, (str, bytes)) or not isinstance(plots, (list, tuple)):
        refuse(f'plots must be a list of pairs such as ("x", "y"); got {plots!r}')
    plot_list = []
    for plot in plots:
        if isinstance(plot, Map):
            _check_map(plot, columns, refuse)
            if plot in plot_list:
                refuse(
                    f"map {(plot.x, plot.y, plot.z)!r} is listed twice; "
                    "give each map once"
                )
            plot_list.append(plot)
            continue
        if isinstance(plot, Plot):
            curves = plot.y if isinstance(plot.y, tuple) else (plot.y,)
            pair = (plot.x, plot.y)
            for item in curves:
                if isinstance(plot.y, tuple) and not isinstance(item, str):
                    refuse(
                        f"plot {pair!r}: y must be a column name or a flat list of "
                        f"column names, not {item!r}; write y=['a', 'b']"
                    )
            for flag in ("log_x", "log_y", "directions"):
                if not isinstance(getattr(plot, flag), bool):
                    refuse(
                        f"plot {pair!r}: {flag} must be True or False; "
                        f"got {getattr(plot, flag)!r}"
                    )
            if isinstance(plot.y, tuple) and plot.x in plot.y:
                refuse(
                    f"plot {pair!r}: x '{plot.x}' cannot also be in the y list; "
                    "draw each y against x, and leave x out of the list"
                )
            if isinstance(plot.y, tuple) and (
                not plot.y or len(set(plot.y)) != len(plot.y)
            ):
                refuse(
                    f"plot {pair!r}: y must be a column name or a non-empty list of "
                    "distinct column names"
                )
        elif not isinstance(plot, (list, tuple)):
            refuse(f'plots must be pairs such as ("x", "y"); got {plot!r}')
        else:
            if len(plot) == 3:
                refuse(
                    f"plot {tuple(plot)!r}: write Map(x, y, z) for a map, "
                    "or give two columns for a line plot"
                )
            if len(plot) != 2:
                refuse(f'plots must be pairs such as ("x", "y"); got {plot!r}')
            pair = tuple(plot)
            curves = (pair[1],)
        for column in (pair[0], *curves):
            if not isinstance(column, str) or not column:
                refuse(
                    f"plot {pair!r}: each of the two must be a column name "
                    f"(a non-empty text); got {column!r}"
                )
            if column not in columns:
                what = "a column name in" if isinstance(pair[1], tuple) else "in"
                refuse(
                    f"plot {pair!r} uses '{column}', which is not {what} "
                    f"columns ({', '.join(columns)})"
                )
        if isinstance(plot, Plot) and plot.by is not None:
            if not isinstance(plot.by, str) or not plot.by:
                refuse(f"plot {pair!r}: by must be a column name; got {plot.by!r}")
            if plot.by not in columns:
                refuse(
                    f"plot {pair!r}: by '{plot.by}' is not in columns "
                    f"({', '.join(columns)})"
                )
            if isinstance(plot.y, tuple):
                refuse(
                    f"plot {pair!r}: by cannot go with a list of y columns; "
                    "give one y column, or leave by out"
                )
            if plot.by == plot.x or plot.by in curves:
                refuse(f"plot {pair!r}: by must be a column other than x and y")
        keeps = isinstance(plot, Plot) and (
            plot.log_x
            or plot.log_y
            or plot.by is not None
            or plot.directions
            or isinstance(plot.y, tuple)
        )
        if (plot if keeps else pair) in plot_list:
            refuse(f"plot {pair!r} is listed twice; give each plot once")
        plot_list.append(plot if keeps else pair)
    return plot_list


def _check_map(plot, columns, refuse):
    """One ``Map`` right, or ``refuse(message)``."""
    ids = (plot.x, plot.y, plot.z)
    for column in ids:
        if not isinstance(column, str) or not column:
            refuse(
                f"map {ids!r}: x, y and z must be column names (non-empty texts); "
                f"got {column!r}"
            )
        if column not in columns:
            refuse(
                f"map {ids!r} uses '{column}', which is not in columns "
                f"({', '.join(columns)})"
            )
    if len(set(ids)) != 3:
        refuse(f"map {ids!r}: x, y and z must be three distinct columns")
    if plot.scale not in _SCALES:
        refuse(
            f"map {ids!r}: scale must be one of {', '.join(_SCALES)}; got {plot.scale!r}"
        )
    for axis in ("xs", "ys"):
        grid = getattr(plot, axis)
        if grid is None:
            continue
        if (
            not isinstance(grid, tuple)
            or not grid
            or not all(
                isinstance(v, (int, float))
                and not isinstance(v, bool)
                and math.isfinite(v)
                for v in grid
            )
        ):
            refuse(
                f"map {ids!r}: {axis} must be a non-empty list of finite numbers, "
                f"for example {axis}=[0, 0.5, 1]; got {grid!r}"
            )
        if any(after <= before for before, after in zip(grid, grid[1:])):
            refuse(
                f"map {ids!r}: {axis} must increase strictly (no repeats, smallest "
                f"first), for example {axis}=[0, 0.5, 1]; got {grid!r}. A downward "
                f"sweep is drawn on an increasing axis: give {axis}=sorted(set(values))"
            )
    if plot.label is not None:
        try:
            check_text(plot.label, f"map {ids!r}: label", '"R"', blank_ok=False)
        except DeclarationError as error:
            refuse(str(error))


def _check_when_values(parameters, refuse):
    """Each ``when`` value must be one of the choices of the parameter it names."""
    by_name = {p["name"]: p for p in parameters}
    for spec in parameters:
        when = spec.get("when")
        if when is None:
            continue
        choices = by_name[when["name"]].get("choices")
        for value in when["values"]:
            if choices is not None and value not in choices:
                refuse(
                    f"argument '{spec['name']}': when value {value!r} is not one of "
                    f"the choices of '{when['name']}' ({', '.join(map(repr, choices))})"
                )


def _usable(kind) -> bool:
    return (
        isinstance(kind, type)
        and issubclass(kind, _kinds.Kind)
        and kind is not _kinds.Kind
        and bool(kind.methods)
    )


def _role(name, annotation, default, empty, refuse, namespace=None):
    """The ``RoleSpec`` of an instrument argument, or None when it is not one."""

    def refuse_role(message):
        refuse(f"'{name}': {message}")

    origin, args = typing.get_origin(annotation), typing.get_args(annotation)
    if origin is typing.Annotated:
        refuse_role(
            "Annotated[...] is not read; write the plain annotation "
            f"('{name}: kinds.SourceMeter') and give options in Role(...), "
            "or in Param(...) for a parameter"
        )
    if origin is list:
        shape, kind = "list", args[0] if len(args) == 1 else None
    elif origin in (typing.Union, types.UnionType):
        rest = [a for a in args if a is not type(None)]
        shape = "optional" if len(args) == 2 and len(rest) == 1 else "union"
        kind = rest[0] if shape == "optional" else None
    else:
        shape, kind = "one", annotation
    if shape in ("list", "optional") and isinstance(kind, (str, typing.ForwardRef)):
        text = kind if isinstance(kind, str) else kind.__forward_arg__
        try:
            kind = eval(text, dict(namespace or {}))  # what eval_str did not reach
        except Exception as problem:
            refuse_role(
                f"the annotation {text!r} cannot be read ({problem}); import the "
                "name at module level, not under TYPE_CHECKING or inside a function"
            )
    is_kind = isinstance(kind, type) and issubclass(kind, _kinds.Kind)
    if not isinstance(default, _Options) and (
        (shape == "one" and not is_kind)
        or (shape == "optional" and isinstance(kind, type) and not is_kind)
    ):
        return None  # a plain type such as ``float`` or ``int | None``: a Param's

    if shape == "union":
        refuse_role(
            "write an optional instrument as 'meter: kinds.SourceMeter | None = None', "
            "with one kind and None"
        )
    if shape == "list" and (typing.get_origin(kind) is not None):
        refuse_role(
            "a list holds plain instruments: write 'sources: list[DCSource] = Roles(max=6)', "
            "not a list of lists or of optional ones"
        )
    if not _usable(kind):
        refuse_role(
            f"{getattr(kind, '__name__', kind)!r} is not a usable kind; "
            "use a kind with methods, such as kinds.SourceMeter"
        )
    shown = kind.__name__
    options = None
    if shape == "list":
        if default is empty:
            refuse_role(
                f"a list of instruments needs its bounds: write "
                f"'{name}: list[{shown}] = Roles(max=6)'"
            )
        if not isinstance(default, Roles):
            refuse_role(
                f"a list takes Roles(...) as its default, such as "
                f"'{name}: list[{shown}] = Roles(max=6)'"
                + ("; Role is for one instrument" if isinstance(default, Role) else "")
            )
        options = default
    else:
        if isinstance(default, Roles):
            refuse_role(
                f"Roles is for a list: write '{name}: list[{shown}] = Roles(...)', "
                f"or Role(...) for one instrument"
            )
        if isinstance(default, Role):
            options = default
        elif shape == "optional" and default is None:
            options = None
        elif shape == "optional":
            refuse_role(
                f"an optional instrument defaults to None or Role(...): write "
                f"'{name}: kinds.{shown} | None = None'"
            )
        elif default is not empty:
            refuse_role(
                f"an instrument has no default; write '{name}: kinds.{shown}' alone, "
                "or give Role(...) for its options"
            )
    settings, ends, label, help_, low, high = (), None, None, None, 0, None
    if options is not None:
        each = options.each
        if each is not None:
            if not (isinstance(each, type) and issubclass(each, Settings)):
                refuse_role(
                    "each must be a Settings subclass, such as "
                    f"'class Source(Settings): ...'; got {each!r}"
                )
            try:
                settings = tuple(each.describe())
            except DeclarationError as error:
                refuse_role(str(error))
        ends = options.at_end
        for key, text, example in (
            ("label", options.label, '"Sources"'),
            ("help", options.help, '"Pick the sources."'),
        ):
            if text is None:
                continue
            try:
                checked = check_text(text, key, example, blank_ok=key != "label")
            except DeclarationError as error:
                refuse_role(str(error))
            if key == "label":
                label = checked
            else:
                help_ = checked
        if isinstance(options, Roles):
            low, high = options.min, options.max
            if isinstance(low, bool) or not isinstance(low, int) or low < 0:
                refuse_role(f"min must be a whole number, 0 or more; got {low!r}")
            if high is not None and (
                isinstance(high, bool) or not isinstance(high, int)
            ):
                refuse_role(f"max must be a whole number or None; got {high!r}")
            if high is not None and high < 1:
                refuse_role(
                    f"max must be 1 or more, or None for no upper bound; got {high!r}"
                )
            if high is not None and high < low:
                refuse_role(f"min {low} is above max {high}; write min <= max")
    own = tuple(kind.at_end)
    if ends is None:
        ends = own
    else:
        if (
            not isinstance(ends, (tuple, list))
            or not ends
            or len(set(ends)) != len(ends)
            or any(end not in _ENDINGS for end in ends)
        ):
            refuse_role(
                'at_end must be a non-empty tuple of "zero" and "keep", each once, '
                f'for example at_end=("keep",); got {ends!r}'
            )
        if any(end not in own for end in ends):
            refuse_role(
                f"at_end {tuple(ends)!r} is more than {shown} allows "
                f"(at_end of the kind: {own!r}); choose from those"
            )
        ends = tuple(ends)
    return RoleSpec(
        name=name,
        kind=kind,
        shape=shape,
        min=low,
        max=high,
        settings=settings,
        at_end=ends,
        label=label,
        help=help_,
    )


def _annotation_texts(func) -> dict:
    """The annotations of ``func`` as written; from 3.14 reading them may itself raise NameError."""
    try:
        import annotationlib  # Python 3.14 and newer
    except ImportError:
        return getattr(func, "__annotations__", {})
    return annotationlib.get_annotations(func, format=annotationlib.Format.STRING)


def _unreadable(func, error) -> str:
    """The message for an annotation of ``func`` that ``eval_str`` could not evaluate."""
    hint = (
        "import every name an annotation uses at module level, not under "
        "TYPE_CHECKING or inside a function"
    )
    namespace = dict(getattr(func, "__globals__", {}))
    for argument, text in _annotation_texts(func).items():
        if isinstance(text, str):
            try:
                eval(text, namespace)
            except Exception as problem:
                return (
                    f"'{argument}': the annotation {text!r} cannot be read "
                    f"({problem}); {hint}"
                )
    return f"the annotations cannot be read ({error}); {hint}"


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
