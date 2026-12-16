"""What the form says about the run, read one way by the checks, the plan, the summary and the run.

``form`` is the experiment's ``self`` in a hook. The names a reading takes and the columns it makes
(R8) are here too, so a clash is found before the run, not in it.
"""

from typing import NamedTuple

MAX_DETECTION = 102_000.0  # Hz: harmonic × frequency, the most the lock-in follows
SOURCES = ("sine", "aux", "keithley_sources")  # the roles whose picks have a ``use``
ROLES = (
    "lockin",
    "sine",
    "aux",
    "keithley_sources",
    "keithley_meters",
    "aux_in",
    "multimeters",
)
RESERVED = ("elapsed",)  # also frequency and detection_frequency, with a lock-in
QUANTITIES = ("X", "Y", "R", "phase")


def picks(form, roles=ROLES):
    """The picked channels of these roles, in the roles' order."""
    found = []
    for role in roles:
        one = getattr(form, role)
        found += one if isinstance(one, list) else [] if one is None else [one]
    return found


def short(pick):
    """The channel's own name: ``aux1`` of ``lockin1:aux1``."""
    return pick.channel.rpartition(":")[2]


def instrument(pick):
    return pick.channel.rpartition(":")[0]


def linear(start, stop, points):
    """``points`` values from ``start`` to ``stop``, the last exact."""
    step = (stop - start) / (points - 1)
    return [start + step * n for n in range(points - 1)] + [stop]


class Axis(NamedTuple):
    key: str  # the plan's key: the pick, or the parameter "frequency"
    field: str  # the field of its ``use``, where a problem is put
    stop_field: str
    name: str
    use: str  # "fixed", "inner" or "outer"
    levels: list  # the values it takes: one if fixed
    settle: float  # seconds after each is set


def source_name(form, pick):
    """A source's column: its channel's own name, the whole channel when two share it."""
    names = [short(p) for p in picks(form)]
    return short(pick) if names.count(short(pick)) == 1 else pick.channel


def axes(form):
    """Every controlled source, the frequency first (when it counts: a lock-in, or swept)."""
    found = []
    ref = form.reference
    if form.lockin is not None or ref.frequency_use != "fixed":
        if ref.frequency_use == "fixed":
            levels, settle = [ref.frequency], 0.0
        else:
            levels = linear(ref.freq_start, ref.freq_stop, ref.freq_points)
            settle = ref.freq_settle
        found.append(
            Axis("frequency", form.field("frequency_use"), form.field("freq_stop"),
                 "frequency", ref.frequency_use, levels, settle)
        )  # fmt: skip
    for pick in picks(form, SOURCES):
        s = pick.settings
        levels = [s.value] if s.use == "fixed" else linear(s.start, s.stop, s.points)
        found.append(
            Axis(pick.field(), pick.field("use"), pick.field("stop"),
                 source_name(form, pick), s.use, levels, s.settle)
        )  # fmt: skip
    return found


def sequence(form):
    """``(axes, inner, outer)``: those the sequence uses; a swept axis it ignores stays at its start."""
    every = axes(form)
    inner = outer = None
    if form.sequence != "single":
        inner = next((a for a in every if a.use == "inner"), None)
    if form.sequence == "map":
        outer = next((a for a in every if a.use == "outer"), None)
    return every, inner, outer


def run_levels(form):
    """What the run sets, by key and in order: fixed once, outer once a row, inner every point."""
    every, inner, outer = sequence(form)
    rows = len(outer.levels) if outer else 1
    found = {}
    for axis in every:
        if axis.key == "frequency" and form.lockin is None:
            continue
        if axis is inner:
            found[axis.key] = [
                v
                for r in range(rows)
                for v in (axis.levels[:: 1 if r % 2 == 0 else -1])
            ]
        else:
            found[axis.key] = axis.levels if axis is outer else axis.levels[:1]
    return found


def points_and_seconds(form):
    """How many points the run takes and about how long, settling and waiting counted."""
    every, inner, outer = sequence(form)
    rows = len(outer.levels) if outer else 1
    points = rows * (len(inner.levels) if inner else 1)
    seconds = sum(a.settle for a in every if a is not inner and a is not outer)
    seconds += rows * (outer.settle if outer else 0)
    seconds += points * ((inner.settle if inner else 0) + form.wait)
    return points, seconds


def named(pick, setting="name", suffix=""):
    """A reading's name: the one typed, else the channel's own (``suffix`` tells V from I)."""
    return getattr(pick.settings, setting, None) or short(pick) + suffix


def reading_columns(form):
    """``[(field, [columns])]``: what each named reading writes (R8), in the roles' order."""
    found = []
    for pick in picks(form, ("lockin", "aux_in", "multimeters")):
        name = named(pick)
        if pick.role == "lockin":
            columns = [
                f"{name}_{q}" for q in QUANTITIES if q in pick.settings.quantities
            ]
            if pick.settings.conversion != "none":
                columns += [column + "_raw" for column in columns]
        else:
            columns = [name, name + "_raw"]
        found.append((pick.field("name"), columns))
    for pick in picks(form, ("keithley_sources", "keithley_meters")):
        s = pick.settings
        mode = getattr(s, "mode", None)
        if getattr(s, "read_v", mode in ("voltmeter", "as_is")):
            name = named(pick, "v_name", "_V")
            found.append((pick.field("v_name"), [name, name + "_raw"]))
        if getattr(s, "read_i", mode in ("ammeter", "as_is")):
            found.append((pick.field("i_name"), [named(pick, "i_name", "_I")]))
    return found


def source_columns(form):
    """The columns of the controlled sources, and of the frequency with a lock-in."""
    taken = []
    for pick in picks(form, SOURCES):
        name = source_name(form, pick)
        taken += [name, name + "_read", name + "_sample"]
    if form.lockin is not None:
        taken += ["frequency", "detection_frequency"]
    return [*RESERVED, *taken]
