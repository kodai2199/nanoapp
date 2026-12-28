"""``@experiment``: a plain function becomes an experiment."""

from __future__ import annotations

import copy
import inspect
import re
import types
import typing
from collections.abc import Mapping
from dataclasses import dataclass, field, replace

from nanoapp_sdk import kinds as _kinds
from nanoapp_sdk._text import check_text, plain, readable
from nanoapp_sdk.errors import DeclarationError
from nanoapp_sdk.declare._signature import (
    arguments_after_run,
    checked_name,
    refuser,
    takes_form,
    where_of,
)
from nanoapp_sdk.declare.drawing import collect
from nanoapp_sdk.declare.params import (
    Line,
    Param,
    Settings,
    _check_folding,
    _check_when,
    with_from_file,
)
from nanoapp_sdk.spec import ColumnSpec, ExperimentSpec, ParamSpec, RoleSpec
from nanoapp_sdk.values import finite_number

__all__ = [
    "Column",
    "DeclaredExperiment",
    "Layout",
    "LayoutError",
    "Map",
    "Plot",
    "Ref",
    "Role",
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


_AT_ENDS = ("zero", "keep")
_STYLES = ("line", "points", "both")
_COLOURS = ("blue", "green", "red", "orange", "purple", "grey")
_TEXTS = ("title", "x_title", "y_title", "y2_title")
_RANGES = ("x_range", "y_range", "y2_range")


class LayoutError(DeclarationError):
    """A ``Layout`` that cannot be used: the same refusals as ``@experiment`` gives.

    The message is the one the decorator would give, without the ``file.py:line:`` start.

    Example:

        >>> from nanoapp_sdk import DeclarationError, Layout
        >>> try:
        ...     Layout({"x": "V"}, plots=[("x", "y")]).check()
        ... except DeclarationError as error:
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
    direction, drawn apart. ``leg`` (keyword only) names a column whose value is ``"up"`` or
    ``"back"`` for each point: the plot card then offers an Up / Back choice, and every plot
    that names the column draws the chosen leg's points only (a run whose points have no value
    in it shows no choice). It is another column than ``x``, ``y`` and ``by``.

    Options, all keyword only and all optional. ``y2``: a column (or list) on a right axis.
    ``last``: an int of 2 or more, the "Last points" switch and its number. ``title``,
    ``x_title``, ``y_title``, ``y2_title``: a text or one text per language (``"en"`` required).
    ``x_range``, ``y_range``, ``y2_range``: ``(low, high)``, the axis holds it, above 0 on a log
    axis (``y2_range`` follows ``log_y``). ``style``: ``"line"``, ``"points"`` or ``"both"``. ``colors``: ``{column: name}``, a name
    of ``blue``, ``green``, ``red``, ``orange``, ``purple``, ``grey``. ``lines``: ``Ref`` lines.
    ``start``: ``{"log_x" | "log_y" | "last" | "fit": bool}``, the switches that start on, only
    those the plot shows (``"last"`` needs ``last=``, ``"fit"`` a range).

    Example:

    >>> from nanoapp_sdk import Plot, experiment
    >>> @experiment(
    ...     name="Gate sweep",
    ...     columns={"vg": "V", "ids": "A"},
    ...     plots=[("vg", "ids"), Plot("vg", "ids", log_y=True)],
    ... )
    ... def gate_sweep(run):
    ...     pass
    >>> gate_sweep.__nanoapp__.spec.plots[1]
    {'x': 'vg', 'y': 'ids', 'log_y': True}
    >>> Plot("vg", ["X", "Y"]), Plot("bias", "I", by="gate")
    (Plot(x='vg', y=('X', 'Y'), log_x=False, log_y=False), Plot(x='bias', y='I', log_x=False, log_y=False, by='gate'))
    """

    x: str
    y: str | tuple
    log_x: bool = field(default=False, kw_only=True)
    log_y: bool = field(default=False, kw_only=True)
    by: str | None = field(default=None, kw_only=True)
    directions: bool = field(default=False, kw_only=True)
    leg: str | None = field(default=None, kw_only=True)
    y2: str | tuple | None = field(default=None, kw_only=True)
    last: int | None = field(default=None, kw_only=True)
    title: str | dict | None = field(default=None, kw_only=True)
    x_title: str | dict | None = field(default=None, kw_only=True)
    y_title: str | dict | None = field(default=None, kw_only=True)
    y2_title: str | dict | None = field(default=None, kw_only=True)
    x_range: tuple | None = field(default=None, kw_only=True)
    y_range: tuple | None = field(default=None, kw_only=True)
    y2_range: tuple | None = field(default=None, kw_only=True)
    style: str = field(default="line", kw_only=True)
    colors: dict | None = field(default=None, kw_only=True)
    lines: tuple = field(default=(), kw_only=True)
    start: dict | None = field(default=None, kw_only=True)

    def __post_init__(self):
        for name in ("y", "y2", "lines", *_RANGES):
            if isinstance(getattr(self, name), list):
                object.__setattr__(self, name, tuple(getattr(self, name)))

    def __hash__(self):  # titles, colours and start are dicts
        return hash(_freeze(tuple(vars(self).values())))

    def __repr__(self):
        text = (
            f"Plot(x={self.x!r}, y={self.y!r}, log_x={self.log_x!r}, "
            f"log_y={self.log_y!r}"
        )
        if self.by is not None:
            text += f", by={self.by!r}"
        if self.directions:
            text += ", directions=True"
        if self.leg is not None:
            text += f", leg={self.leg!r}"
        return text + ")"


@dataclass(frozen=True)
class Ref:
    """A thin dashed reference line across a plot: ``Ref(y=0)`` or ``Ref(x=1.5, label="V_th")``.

    Exactly one of ``x`` and ``y`` (a number); ``label`` is a text or one text per language.
    Give them in ``Plot(lines=[...])``.

    Example:

    >>> from nanoapp_sdk import Plot, Ref
    >>> Plot("vg", "ids", lines=[Ref(y=0)]).lines
    (Ref(x=None, y=0, label=None),)
    """

    x: float | None = field(default=None, kw_only=True)
    y: float | None = field(default=None, kw_only=True)
    label: str | dict | None = field(default=None, kw_only=True)

    def __hash__(self):
        return hash(_freeze((self.x, self.y, self.label)))


@dataclass(frozen=True)
class Map:
    """A map: the value ``z`` drawn as a coloured cell at each ``(x, y)``.

    ``Map(x, y, z)`` names three distinct columns. ``xs`` and ``ys`` (keyword only) are the
    values of the grid, in the order the axes show them: left out, the grid is built from
    the points as they arrive. A cell stays empty until its point comes, in any order.
    ``scale`` is ``"linear"``, ``"log"`` or ``"symmetric"`` (around zero, for signed
    values such as X, Y or a phase). ``label`` is a text or one text per language. ``leg``
    names the column that says which leg of a sweep a point belongs to (``"up"`` or
    ``"back"``), as for ``Plot``: the map draws the chosen leg's points only.

    Example:

    >>> from nanoapp_sdk import Map, experiment
    >>> @experiment(
    ...     name="Map",
    ...     columns={"vg": "V", "bias": "V", "r": "Ohm"},
    ...     plots=[Map("vg", "bias", "r", xs=[0, 1], ys=[0, 0.5], scale="log")],
    ... )
    ... def demo(run):
    ...     pass
    >>> demo.__nanoapp__.spec.plots[0]["scale"]
    'log'
    """

    x: str
    y: str
    z: str
    xs: tuple | None = field(default=None, kw_only=True)
    ys: tuple | None = field(default=None, kw_only=True)
    scale: str = field(default="linear", kw_only=True)
    label: str | dict | None = field(default=None, kw_only=True)
    leg: str | None = field(default=None, kw_only=True)

    def __post_init__(self):
        for key in ("xs", "ys"):
            if isinstance(getattr(self, key), list):
                object.__setattr__(self, key, tuple(getattr(self, key)))

    def __hash__(self):  # ``label`` may be a dict, which the generated hash cannot take
        return hash(
            (
                self.x,
                self.y,
                self.z,
                self.xs,
                self.ys,
                self.scale,
                _freeze(self.label),
                self.leg,
            )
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
    carries. ``at_end`` is a non-empty tuple of ``"zero"`` and ``"keep"``, the values the
    run may give it, a part of the kind's own and the first the default; left out, the
    kind's own. ``label`` and ``help`` are texts for the form.

    Example:

    >>> from nanoapp_sdk import Role, experiment, kinds
    >>> @experiment(name="Gate", columns={"v": "V"})
    ... def gate(run, out: kinds.SourceMeter | None = Role(at_end=("keep",))):
    ...     pass
    >>> role = gate.__nanoapp__.spec.roles[0]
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
    >>> role = many.__nanoapp__.spec.roles[0]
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


@dataclass(frozen=True)
class Column:
    """A column with a unit and a label people read, in ``@experiment(columns=...)``.

    ``columns={"ids": "A"}`` says only the unit. ``Column("A", label=...)`` also gives
    the column a label, a text or one text per language (``"en"`` required), used to
    name it in tables and plots ("Ids against Vg"); without one the column's name is made readable
    (``vg_start`` shows as "Vg start"; keep the unit out of it, the unit has its own place).

    NanoApp adds one column to every point itself: ``elapsed``, in seconds since the run began,
    pauses included. Do not declare it (the name is refused) and do not emit it; plots cannot use
    it, so to draw against time declare a time column of your own.

    Example:

        >>> from nanoapp_sdk import Column, experiment
        >>> @experiment(
        ...     name="Gate sweep",
        ...     columns={"vg": "V", "ids": Column("A", label={"en": "Ids", "it": "Ids"})},
        ... )
        ... def gate_sweep(run):
        ...     pass
        >>> gate_sweep.__nanoapp__.spec.units
        {'vg': 'V', 'ids': 'A'}
        >>> [column.label for column in gate_sweep.__nanoapp__.spec.columns]
        ['Vg', {'en': 'Ids', 'it': 'Ids'}]
    """

    unit: str
    label: str | dict | None = field(default=None, kw_only=True)

    def __hash__(self):  # ``label`` may be a dict
        return hash((self.unit, _freeze(self.label)))


@dataclass(frozen=True)
class DeclaredExperiment:
    """What ``@experiment`` made of a function, stored as ``function.__nanoapp__``.

    ``spec`` is the description (what the manifest holds and the core reads); the rest is
    what only the process that runs the function has: the function, the author's three
    callables, the kind class of each role, and the columns that draw on a log axis.
    """

    spec: ExperimentSpec
    func: object
    kinds: Mapping[str, type]  # role name -> its kind class
    check: object = None  # check(form), if given
    layout: object = None  # layout(form), if given: returns columns and plots
    confirm: object = None  # confirm(form), if given
    plan: object = None  # plan(form), if given: each pick's levels, in the order set
    drawing: object = None  # drawing(form), if given: beside the fields with no heading
    drawings: Mapping = field(default_factory=dict)  # heading text -> drawing(form)
    from_files: Mapping = field(default_factory=dict)  # heading -> (file, fn)
    log_columns: frozenset = frozenset()

    def at_end_of(self, role: RoleSpec) -> tuple:
        """The at_end values a run may give ``role``: its own, else its kind's."""
        if role.at_end is not None:
            return role.at_end
        return tuple(self.kinds[role.name].at_end)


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


def _column_specs(units: dict, labels: dict) -> tuple[ColumnSpec, ...]:
    """The columns as declared: name, unit and the label people read (``labels``)."""
    return tuple(
        ColumnSpec(name, unit, copy.deepcopy(labels.get(name)))
        for name, unit in units.items()
    )


def _plot_blocks(plots) -> tuple:
    """The plots as the manifest holds them: a pair ``[x, y]``, or a table of options."""
    return tuple(_plot_block(plot) for plot in plots)


def _plot_block(plot) -> list | dict:
    if isinstance(plot, Map):
        block = {"map": True, "x": plot.x, "y": plot.y, "z": plot.z}
        if plot.scale != "linear":
            block["scale"] = plot.scale
        for key in ("xs", "ys"):
            if getattr(plot, key) is not None:
                block[key] = list(getattr(plot, key))
        if plot.label is not None:
            block["label"] = copy.deepcopy(plot.label)
        if plot.leg is not None:
            block["leg"] = plot.leg
        return block
    if isinstance(plot, Plot):
        block = {
            "x": plot.x,
            "y": list(plot.y) if isinstance(plot.y, tuple) else plot.y,
        }
        if plot.by is not None:
            block["by"] = plot.by
        if plot.log_x:
            block["log_x"] = True
        if plot.log_y:
            block["log_y"] = True
        if plot.directions:
            block["directions"] = True
        if plot.leg is not None:
            block["leg"] = plot.leg
        for key in ("y2", "last", *_TEXTS, *_RANGES, "colors", "start"):
            if getattr(plot, key) is not None:
                block[key] = _plain(getattr(plot, key))
        if plot.style != "line":
            block["style"] = plot.style
        if plot.lines:
            block["lines"] = [
                {
                    key: _plain(getattr(ref, key))
                    for key in ("x", "y", "label")
                    if getattr(ref, key) is not None
                }
                for ref in plot.lines
            ]
        return block
    return [plot[0], plot[1]]


def _plain(value):
    """``value`` as manifest data: tuples as lists, dicts copied."""
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return copy.deepcopy(value)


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

        units, labels = _check_columns(self.columns, refuse, defaults=False)
        plots = _check_plots(self.plots, units, refuse)
        columns = {
            name: Column(unit, label=labels[name]) if name in labels else unit
            for name, unit in units.items()
        }
        return Layout(columns, tuple(plots))


# the words that differ between the messages of @experiment and @analysis: the name's
# example, what an argument may be besides a parameter, "needs", the columns' example
# and who returns the plots
_WORDS = {
    "experiment": (
        '"Transfer curve"',
        "parameter or instrument",
        "the experiment",
        '{"v": "V"}',
        "the layout",
    ),
    "analysis": (
        '"Threshold voltage"',
        "parameter",
        "an analysis",
        '{"vth": "V"}',
        "layout",
    ),
}


def _read(target, kind, name, hooks, columns, plots):
    """The part of a declaration ``@experiment`` and ``@analysis`` share, from the target
    to its columns and plots."""
    example_name, other, needs, example_columns, layout_returns = _WORDS[kind]
    if isinstance(target, type):
        from nanoapp_sdk.declare.classes import read

        where, items, hooks, run_func, drawn_by = read(target, kind, hooks)
        refuse = refuser(where)
        namespace = (
            run_func.__globals__
        )  # the module's, registered in sys.modules or not
    else:
        where, run_func, namespace = where_of(target), target, target.__globals__
        drawn_by = []
        refuse = refuser(where)
        items = [
            (arg.name, arg.annotation, arg.default)
            for arg in arguments_after_run(target, refuse, other)
        ]

    text = checked_name(refuse, name, f"the {kind}'s name", example_name)
    for option, given in hooks.items():
        if given is not None and not takes_form(given):
            refuse(
                f"{option} must be a function of one argument, the form: "
                f"write 'def {option}(form): ...'; got {given!r}"
            )
    shown_layout = hooks["layout"]
    if columns is not None and shown_layout is not None:
        refuse("give columns={...} or layout=..., not both")
    if columns is None and shown_layout is None:
        refuse(
            f"give columns={{...}} or layout=...; {needs} needs one of them, "
            f"for example columns={example_columns}"
        )
    if shown_layout is not None:
        if plots:
            refuse(
                f"plots must be empty with layout=...: {layout_returns} returns the "
                "plots, write Layout(columns, plots=[...])"
            )
        units, labels, plot_list = {}, {}, []
    else:
        units, labels = _check_columns(columns, refuse)
        plot_list = _check_plots(plots, units, refuse)
    common_spec = {
        "entry": f"{target.__module__}:{target.__name__}",
        "name": text,
        "columns": _column_specs(units, labels),
        "plots": _plot_blocks(plot_list),
        "layout": shown_layout is not None,
        "check": hooks["check"] is not None,
    }
    common = {
        "func": run_func,
        "check": hooks["check"],
        "layout": shown_layout,
        "log_columns": log_columns_of(plot_list),
    }
    return where, refuse, namespace, items, drawn_by, hooks, common_spec, common


def _check_fields(parameters, settings, where, refuse) -> list:
    """``parameters`` with their ``when`` checked; ``settings`` are those of the roles."""
    where = where.rstrip(":")
    try:
        parameters = _check_when(parameters, where)
    except DeclarationError as error:
        refuse(str(error).removeprefix(where + ": "))
    _check_when_values(parameters, refuse)
    try:
        _check_folding([*parameters, *settings], where)
    except DeclarationError as error:
        refuse(str(error).removeprefix(where + ": "))
    return parameters


def experiment(
    *,
    name: str,
    columns: dict | None = None,
    plots=(),
    in_name=(),
    check=None,
    layout=None,
    confirm=None,
    plan=None,
    drawing=None,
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
    the start) are functions of the form too, and so is ``plan``: it returns what the
    run will set, ``{key: [level, ...]}`` with the levels of each pick (``"sine"``, ``"aux[1]"``)
    or parameter, in the order the run sets them (or ``{"levels": {...}, "seconds": 90.0, "points": 861}``, which adds the time the
    run is expected to take and the points it measures, and ``"rows"``, the points of one repeat). The window draws it as a preview from the form, before the run.
    ``drawing=fn`` (``fn(form)`` returns a list of ``Path``) draws a small picture beside the
    fields that have no heading; ``Heading("Sweep", drawing=fn)`` does so beside a heading.

    ``in_name`` lists the parameters (``in_name=("vds",)``) whose values go into the name
    of the run's folder; each must be a parameter of the function (not a ``File``), and
    none may be listed twice. A ``when`` of a parameter must name another parameter, and
    its values must fit that parameter.

    ``analyses`` lists the ids of the analyses this experiment suggests: ``"<name>"`` for one
    in this plugin, ``"<plugin>:<name>"`` for one in another, where ``<name>`` is the
    analysis's function name (``analyses=("fet-analyses:threshold_voltage",)``); the app
    offers them first for its runs. A suggestion of a plugin that is not installed is
    skipped; ``sync`` and ``check`` refuse an unknown name in this plugin.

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
    >>> gate_sweep.__nanoapp__.spec.name
    'Gate sweep'
    >>> result = testing.start(gate_sweep).wait()
    >>> [point["vg"] for point in result.points]
    [0.0, 0.5, 1.0]
    >>> result.log, result.progress
    (['swept up to 1.0 V'], (2, 2))
    """

    def decorate(target):
        hooks = {"check": check, "layout": layout, "confirm": confirm, "plan": plan}
        where, refuse, namespace, items, drawn_by, hooks, common_spec, common = _read(
            target,
            "experiment",
            name,
            hooks,
            columns,
            plots,
        )

        roles, kinds, parameters = [], {}, []
        for item in items:
            if isinstance(item, ParamSpec):  # a field of a block, described already
                parameters.append(item)
                continue
            arg_name, annotation, default = item
            if isinstance(default, Param):
                try:
                    spec = default.describe(arg_name, annotation)
                    parameters.append(
                        replace(spec, line=default.line) if default.line else spec
                    )
                except DeclarationError as error:
                    refuse(str(error))
                continue
            if isinstance(default, Line):
                refuse(
                    f"'{arg_name}': a Line goes in a class's Heading members, not here"
                )
            role = _role(
                arg_name,
                annotation,
                default,
                inspect.Parameter.empty,
                refuse,
                namespace,
            )
            if role is None:
                refuse(
                    f"'{arg_name}': write an instrument as '{arg_name}: kinds.SourceMeter' "
                    f"or a parameter as '{arg_name}: float = Param(0.5, unit=\"V\")'"
                )
            roles.append(role[0])
            kinds[role[0].name] = role[1]

        settings = (s for role in roles for s in role.settings)
        parameters = _check_fields(parameters, settings, where, refuse)
        drawings = collect(items, drawn_by, refuse)
        if drawing is not None and not takes_form(drawing):
            refuse(
                "drawing must be a function of one argument, form: "
                f"write 'def overview(form): ...'; got {drawing!r}"
            )
        parameters = _with_drawings(parameters, drawings, refuse)
        parameters, from_files = with_from_file(items, parameters, refuse)
        listed = _check_in_name(in_name, parameters, refuse)
        listed_analyses = _check_analyses(analyses, refuse)
        target.__nanoapp__ = DeclaredExperiment(
            spec=ExperimentSpec(
                roles=tuple(roles),
                parameters=tuple(parameters),
                confirm=hooks["confirm"] is not None,
                plan=hooks["plan"] is not None,
                drawing=drawing is not None,
                in_name=tuple(listed),
                analyses=tuple(listed_analyses),
                **common_spec,
            ),
            kinds=kinds,
            confirm=hooks["confirm"],
            plan=hooks["plan"],
            drawing=drawing,
            drawings=drawings,
            from_files=from_files,
            **common,
        )
        return target

    return decorate


def _with_drawings(parameters, drawings, refuse) -> list:
    """``parameters`` with ``drawing`` set on every field under a heading that has one."""
    heads = {plain(p.heading) for p in parameters if p.heading is not None}
    for name in drawings:
        if name not in heads:
            refuse(
                f"heading '{name}' is drawn (drawing=, @drawn) but no parameter is under it"
            )
    return [
        replace(p, drawing=True)
        if p.heading is not None and plain(p.heading) in drawings
        else p
        for p in parameters
    ]


def _check_in_name(in_name, parameters, refuse) -> list:
    """The ``in_name`` parameter names, right, or ``refuse(message)``."""
    if isinstance(in_name, str) or not isinstance(in_name, (list, tuple)):
        refuse(
            f'in_name must be a tuple of parameter names such as ("vds",); got {in_name!r}'
        )
    listed = []
    types_of = {p.name: p.type for p in parameters}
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


_ANALYSIS_ID = re.compile(r"([^:\s]+:)?[^\W\d]\w*")


def _check_analyses(analyses, refuse) -> list:
    """The analysis ids ``analyses`` lists, right, or ``refuse(message)``."""
    example = '("fet-analyses:threshold_voltage",)'
    if isinstance(analyses, str) or not isinstance(analyses, (list, tuple)):
        refuse(
            f"analyses must be a tuple of analysis ids such as {example}; got {analyses!r}"
        )
    listed = []
    for item in analyses:
        if not isinstance(item, str) or not _ANALYSIS_ID.fullmatch(item):
            refuse(
                "analyses must list analysis ids, '<name>' (in this plugin) "
                f"or '<plugin>:<name>', such as {example}; got {item!r}"
            )
        if item in listed:
            refuse(f"analyses lists '{item}' twice")
        listed.append(item)
    return listed


def _check_columns(columns, refuse, defaults=True) -> tuple:
    """``(units, labels)`` of a columns dict, or ``refuse(message)``.

    A column without a label gets its readable name (``vg_start`` is ``Vg start``), unless
    ``defaults`` is false.
    """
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
        if label is None:
            if defaults and isinstance(column, str):
                labels[column] = readable(column)
        else:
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
        if isinstance(plot, Plot):
            _check_leg(plot.leg, (plot.x, *curves, plot.by), pair, columns, refuse)
            _check_options(plot, curves, columns, refuse)
        keeps = isinstance(plot, Plot) and (
            isinstance(plot.y, tuple) or plot != Plot(plot.x, plot.y)
        )
        if (plot if keeps else pair) in plot_list:
            refuse(f"plot {pair!r} is listed twice; give each plot once")
        plot_list.append(plot if keeps else pair)
    return plot_list


def _finite(value) -> bool:
    """A number (not a bool) that is neither nan nor inf nor too large to be one."""
    return type(value) in (int, float) and abs(value) < 1e300


def _check_options(plot, curves, columns, refuse):
    """The plot options set of ``plot``, or ``refuse(message)`` naming the keyword and value."""
    pair = (plot.x, plot.y)

    def bad(key, value, why):
        refuse(f"plot {pair!r}: {key} {why}; got {value!r}")

    for key, kind in (("lines", tuple), ("colors", dict), ("start", dict)):
        value = getattr(plot, key)
        if not isinstance(value, kind) and (value is not None or kind is tuple):
            bad(key, value, f"must be a {kind.__name__}")
    y2 = (
        () if plot.y2 is None else plot.y2 if isinstance(plot.y2, tuple) else (plot.y2,)
    )
    taken = (plot.x, *curves, plot.by, plot.leg)
    if plot.y2 is not None and (
        any(not isinstance(n, str) or n not in columns or n in taken for n in y2)
        or not y2
        or len(set(y2)) < len(y2)
    ):
        bad("y2", plot.y2, "must be columns, each once, not x, y, by or leg")
    if plot.last is not None and (type(plot.last) is not int or plot.last < 2):
        bad("last", plot.last, "must be a whole number of 2 or more")
    for key in _TEXTS:
        if getattr(plot, key) is not None:
            check_text(
                getattr(plot, key), f"plot {pair!r}: {key}", '"Gate"', blank_ok=False
            )
    for key in _RANGES:
        low_high, log = (
            getattr(plot, key),
            plot.log_x if key == "x_range" else plot.log_y,
        )
        if low_high is None:
            continue
        if not (
            isinstance(low_high, tuple)
            and len(low_high) == 2
            and all(_finite(v) for v in low_high)
            and low_high[0] < low_high[1]
        ):
            bad(
                key,
                low_high,
                "must be (low, high), two finite numbers with low below high",
            )
        if log and low_high[0] <= 0:
            bad(key, low_high, "must be above 0 on a log axis")
    for key in ("y2_title", "y2_range"):
        if plot.y2 is None and getattr(plot, key) is not None:
            bad(key, getattr(plot, key), "needs y2")
    if plot.style not in _STYLES:
        bad("style", plot.style, f"must be one of {', '.join(_STYLES)}")
    plotted = (*curves, *y2)
    for column, name in (plot.colors or {}).items():
        if column not in plotted:
            bad(
                "colors",
                column,
                f"names a column the plot does not draw ({', '.join(plotted)})",
            )
        if name not in _COLOURS:
            bad("colors", name, f"must be one of {', '.join(_COLOURS)}")
    for ref in plot.lines:
        if not isinstance(ref, Ref) or (ref.x is None) == (ref.y is None):
            bad("lines", ref, "must be Ref(x=...) or Ref(y=...), exactly one")
        value = ref.x if ref.y is None else ref.y
        if not _finite(value):
            bad("lines", ref, "needs a finite number")
        if ref.label is not None:
            check_text(
                ref.label, f"plot {pair!r}: lines label", '"V_th"', blank_ok=False
            )
    shown = {
        "log_x": True,
        "log_y": True,
        "last": plot.last is not None,
        "fit": any(getattr(plot, key) is not None for key in _RANGES),
    }
    for key, value in (plot.start or {}).items():
        if not shown.get(key) or not isinstance(value, bool):
            bad(
                "start",
                {key: value},
                "names a switch the plot shows, set to True or False",
            )


def _check_leg(leg, used, pair, columns, refuse):
    """A plot's ``leg``: none, or a column that the plot does not draw."""
    if leg is None:
        return
    if not isinstance(leg, str) or not leg:
        refuse(f"plot {pair!r}: leg must be a column name; got {leg!r}")
    if leg not in columns:
        refuse(f"plot {pair!r}: leg '{leg}' is not in columns ({', '.join(columns)})")
    if leg in used:
        refuse(
            f"plot {pair!r}: leg must be a column other than the ones the plot draws"
        )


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
    _check_leg(plot.leg, ids, ids, columns, refuse)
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
            or not all(finite_number(v) for v in grid)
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
    by_name = {p.name: p for p in parameters}
    for spec in parameters:
        when = spec.when
        if when is None:
            continue
        choices = by_name[when.name].choices
        for value in when.values:
            if choices is not None and value not in choices:
                refuse(
                    f"argument '{spec.name}': when value {value!r} is not one of "
                    f"the choices of '{when.name}' ({', '.join(map(repr, choices))})"
                )


def _usable(kind) -> bool:
    return (
        isinstance(kind, type)
        and issubclass(kind, _kinds.Kind)
        and kind is not _kinds.Kind
        and bool(kind.methods)
    )


def _role(name, annotation, default, empty, refuse, namespace=None):
    """``(RoleSpec, kind class)`` of an instrument argument, or None when it is not one."""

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
            or any(end not in _AT_ENDS for end in ends)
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
    role = RoleSpec(
        name=name,
        kind=shown,
        methods=tuple(kind.methods),
        shape=shape,
        min=low,
        max=high,
        at_end=None if ends == own else ends,
        settings=settings,
        label=label,
        help=help_,
    )
    return role, kind
