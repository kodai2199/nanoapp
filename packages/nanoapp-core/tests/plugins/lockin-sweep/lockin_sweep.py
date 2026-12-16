"""Test experiment: a lock-in sweep, one point, a line or a serpentine map.

The kinds below are this plugin's own copies of the ones the SR830 and the simulated lock-in
declare (``sr830``, ``sim-lock-in``), by name and listing only the methods used here: a driver
that has the methods plays the kind, and nothing is imported from the driver's plugin
(``test_kind_copies_agree`` keeps the copies true). The reference frequency is a field of the
form: the run sets it through the lock-in role, which carries ``set_frequency`` (one role per
channel).

Each source (a DC output) is fixed (set once), the inner axis (swept fastest) or the outer
axis (stepped once per row; the inner direction reverses on each row, a serpentine).
The table has one column per source, named after the channel's own name: the text after
the last ":" of the channel (``Rack:aux1`` gives ``aux1``), the whole text when two sources
would get the same name. Then X, Y, R, phase and, when a meter is given, ``meter``.
"""

import math

from nanoapp_sdk import Layout, Map, Param, Plot, Roles, Settings, experiment, kinds

_MAX_FREQUENCY = 102000  # Hz: the highest the lock-in follows, harmonic times frequency
_RESERVED = ("X", "Y", "R", "phase", "meter", "elapsed")


# --8<-- [start:kinds]
class LockIn(kinds.Kind):
    label = {"en": "Lock-in", "it": "Lock-in"}
    methods = ("set_reference", "set_filter", "read_xy", "set_frequency", "frequency")
    limits = ("max_frequency",)
    limit_units = {"max_frequency": "Hz"}
    setting = ("frequency", "Hz", "set_frequency")
    level = "frequency"
    bound = "max_frequency"
    at_end = ("keep",)


class DCSource(kinds.Kind):
    label = {"en": "DC source", "it": "Sorgente DC"}
    methods = ("set_level", "level")
    limits = ("max_level", "max_step", "step_delay")
    limit_units = {"max_level": "V", "max_step": "V", "step_delay": "s"}
    setting = ("level", "V", "set_level")
    level = "level"
    bound = "max_level"
    at_end = ("zero", "keep")


class Voltmeter(kinds.Kind):
    label = {"en": "Voltmeter", "it": "Voltmetro"}
    methods = ("read_voltage",)
    at_end = ("keep",)


# --8<-- [end:kinds]


# --8<-- [start:settings]
class Source(Settings):
    use: str = Param(
        "fixed",
        choices=("fixed", "inner", "outer"),
        choice_labels={
            "fixed": {"en": "Fixed", "it": "Fisso"},
            "inner": {"en": "Inner axis", "it": "Asse interno"},
            "outer": {"en": "Outer axis", "it": "Asse esterno"},
        },
        label={"en": "Use", "it": "Uso"},
        help={
            "en": "Fixed: set once. Inner: swept fastest. Outer: stepped once per row.",
            "it": "Fisso: impostato una volta. Interno: l'asse veloce. Esterno: un passo per riga.",
        },
    )
    value: float = Param(
        0.0, unit="V", label={"en": "Value", "it": "Valore"}, when=("use", "fixed")
    )
    start: float = Param(
        0.0,
        unit="V",
        label={"en": "Start", "it": "Inizio"},
        when=("use", ["inner", "outer"]),
    )
    stop: float = Param(
        1.0,
        unit="V",
        label={"en": "Stop", "it": "Fine"},
        when=("use", ["inner", "outer"]),
    )
    points: int = Param(
        11,
        min=2,
        max=201,
        label={"en": "Points", "it": "Punti"},
        when=("use", ["inner", "outer"]),
    )


# --8<-- [end:settings]


# -- what the form and the run share ---------------------------------------------------


def _short(channel):
    return channel.rpartition(":")[2]


def _names(channels):
    """One column name per channel text: the short one, the whole text if two clash."""
    short = [_short(c) for c in channels]
    return [s if short.count(s) == 1 else c for s, c in zip(short, channels)]


def _axes(items):
    """``(inner, outer)``: the first item of each use, or None (items: picks or ports)."""
    inner = next((s for s in items if s.settings.use == "inner"), None)
    outer = next((s for s in items if s.settings.use == "outer"), None)
    return inner, outer


def _values(settings):
    """The levels of one swept source, from start to stop, the last one exact."""
    n, a, b = settings.points, settings.start, settings.stop
    return [a + (b - a) * i / (n - 1) for i in range(n - 1)] + [b]


def _grid(settings):
    """The values of a swept source, smallest first: a map is drawn on an increasing axis."""
    return sorted(set(_values(settings)))


# -- check, layout, confirm: run in the worker, on the form -------------------------


# --8<-- [start:check-axes]
def check(form):
    problems = {}
    inner = [s for s in form.sources if s.settings.use == "inner"]
    outer = [s for s in form.sources if s.settings.use == "outer"]
    if len(inner) > 1:
        problems[inner[1].field("use")] = {
            "en": "Only one source can be the inner axis",
            "it": "Solo una sorgente può essere l'asse interno",
        }
    # --8<-- [end:check-axes]
    if len(outer) > 1:
        problems[outer[1].field("use")] = {
            "en": "Only one source can be the outer axis",
            "it": "Solo una sorgente può essere l'asse esterno",
        }
    if outer and not inner:
        problems[outer[0].field("use")] = {
            "en": "An outer axis needs an inner axis: set another source to Inner",
            "it": "Un asse esterno richiede un asse interno: imposta un'altra sorgente su Interno",
        }
    for source in form.sources:
        swept = source.settings.use in ("inner", "outer")
        if (
            swept
            and source.settings.points > 1
            and source.settings.start == source.settings.stop
        ):
            problems.setdefault(
                source.field("stop"),
                {
                    "en": "Start and stop are the same: the sweep has one value, not several points",
                    "it": "Inizio e fine coincidono: lo sweep ha un solo valore, non più punti",
                },
            )
    top = form.harmonic * form.frequency
    if top > _MAX_FREQUENCY:
        problems[form.field("harmonic")] = {
            "en": f"Harmonic times frequency is {top:g} Hz; the lock-in follows up to {_MAX_FREQUENCY} Hz",
            "it": f"Armonica per frequenza fa {top:g} Hz; il lock-in arriva a {_MAX_FREQUENCY} Hz",
        }
    names = _names([s.channel for s in form.sources])
    for pick, name in zip(form.sources, names):
        if name in _RESERVED or names.count(name) > 1:
            problems.setdefault(
                pick.field(),
                {
                    "en": f"The column name '{name}' is taken; pick another channel",
                    "it": f"Il nome di colonna '{name}' è già usato; scegli un altro canale",
                },
            )
    return problems


# --8<-- [start:layout]
def layout(form):
    names = dict(zip(map(id, form.sources), _names([s.channel for s in form.sources])))
    columns = {names[id(s)]: "V" for s in form.sources}
    columns |= {"X": "V", "Y": "V", "R": "V", "phase": "deg"}
    if form.meter is not None:
        columns["meter"] = "V"
    inner, outer = _axes(form.sources)
    if inner is None:
        return Layout(columns)  # one point: nothing to draw against
    x = names[id(inner)]
    if outer is None:
        return Layout(columns, plots=[Plot(x, ["X", "Y"]), Plot(x, "R")])
    y = names[id(outer)]
    xs, ys = _grid(inner.settings), _grid(outer.settings)
    return Layout(
        columns,
        plots=[
            Map(x, y, "R", xs=xs, ys=ys),
            Map(x, y, "X", scale="symmetric", xs=xs, ys=ys),
        ],
    )


# --8<-- [end:layout]


def summary(form):
    names = dict(zip(map(id, form.sources), _names([s.channel for s in form.sources])))
    inner, outer = _axes(form.sources)
    if inner is None:
        what = {"en": "One point", "it": "Un solo punto"}
    else:
        a, b = inner.settings, outer.settings if outer else None
        n = a.points * (b.points if b else 1)
        sweep = f"{names[id(inner)]} {a.start:g} to {a.stop:g} V"
        sweep_it = f"{names[id(inner)]} da {a.start:g} a {a.stop:g} V"
        if outer is not None:
            sweep += f", then {names[id(outer)]} {b.start:g} to {b.stop:g} V"
            sweep_it += f", poi {names[id(outer)]} da {b.start:g} a {b.stop:g} V"
        what = {
            "en": f"Sweeps {sweep}: {n} points",
            "it": f"Sweep di {sweep_it}: {n} punti",
        }
    # The form does not carry the at_end chosen for each instrument, so the line says
    # what each kind does by default.
    return [
        what,
        {
            "en": f"Reference {form.frequency:g} Hz, harmonic {form.harmonic}, time constant {form.tau:g} s",
            "it": f"Riferimento {form.frequency:g} Hz, armonica {form.harmonic}, costante di tempo {form.tau:g} s",
        },
        {
            "en": "At the end the sources go back to 0 V unless you chose to keep them on; the lock-in stays as it is",
            "it": "Alla fine le sorgenti tornano a 0 V salvo che tu scelga di lasciarle accese; il lock-in resta com'è",
        },
    ]


# -- the experiment ------------------------------------------------------------------


# --8<-- [start:declaration]
@experiment(
    name={"en": "Lock-in sweep", "it": "Sweep lock-in"},
    layout=layout,
    check=check,
    confirm=summary,
)
def lockin_sweep(
    run,
    lockin: LockIn,
    sources: list[DCSource] = Roles(max=6, each=Source),
    meter: Voltmeter | None = None,
    frequency: float = Param(
        137.0,
        unit="Hz",
        min=0.001,
        max=102000,
        label={"en": "Frequency", "it": "Frequenza"},
        heading={"en": "Reference", "it": "Riferimento"},
    ),
    harmonic: int = Param(
        1,
        min=1,
        max=19999,
        label={"en": "Harmonic", "it": "Armonica"},
        heading={"en": "Reference", "it": "Riferimento"},
    ),
    tau: float = Param(
        0.1,
        unit="s",
        min=1e-5,
        label={"en": "Time constant", "it": "Costante di tempo"},
        heading="Timing",
    ),
    wait: float = Param(
        0.0,
        unit="s",
        min=0.0,
        label={"en": "Wait at each point", "it": "Attesa a ogni punto"},
        heading="Timing",
    ),
):
    # --8<-- [end:declaration]
    names = dict(zip(map(id, sources), _names([s.channel for s in sources])))
    inner, outer = _axes(sources)
    if outer is not None and inner is None:
        raise ValueError("an outer axis needs an inner axis")
    lockin.set_frequency(frequency)
    lockin.set_reference(harmonic)
    lockin.set_filter(tau, 12)
    levels = {}
    # --8<-- [start:settings-read]
    for source in sources:
        if source.settings.use == "fixed":
            levels[id(source)] = source.settings.value
            source.set_level(source.settings.value)
    # --8<-- [end:settings-read]
    rows = [None] if outer is None else _values(outer.settings)
    across = [None] if inner is None else _values(inner.settings)
    total = len(rows) * len(across)
    done = 0
    for row, outer_level in enumerate(rows):
        for level in across if row % 2 == 0 else across[::-1]:  # serpentine
            if inner is not None:
                levels[id(inner)] = level
                inner.set_level(level)
            if outer is not None:
                levels[id(outer)] = outer_level
                outer.set_level(outer_level)
            run.sleep(wait)
            point = {names[id(s)]: levels[id(s)] for s in sources}
            x, y = lockin.read_xy()
            point |= {
                "X": x,
                "Y": y,
                "R": math.hypot(x, y),
                "phase": math.degrees(math.atan2(y, x)),
            }
            if meter is not None:
                point["meter"] = meter.read_voltage()
            run.emit(**point)
            done += 1
            run.progress(done, total)
