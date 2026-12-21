"""The columns and plots the form gives the run (R8, R9), and the readings they come from."""

from typing import NamedTuple

from nanoapp_sdk import Layout, Map, Plot

from lock_in import conversions
from lock_in.axes import QUANTITIES, SOURCES, named, picks, sequence, source_name
from lock_in.texts import t


class Scalar(NamedTuple):
    """A reading of one number: ``pick.port.<method>()``, in ``unit`` as the instrument gives it."""

    pick: object
    method: str
    name: str
    unit: str
    ac: bool

    @property
    def converted(self):
        return self.unit == "V" and self.pick.settings.conversion != "none"

    @property
    def columns(self):
        """``{column: unit}``: the converted value is ``name``, the instrument's own ``name_raw``."""
        if not self.converted:
            return {self.name: self.unit}
        return {
            self.name: conversions.unit(self.pick.settings, self.unit),
            self.name + "_raw": self.unit,
        }


def scalars(form):
    """The single-number readings, in the roles' order (AUX IN, multimeters, Keithleys)."""
    found = []
    for pick in picks(form, ("aux_in", "multimeters")):
        ac = pick.role == "multimeters" and pick.settings.mode == "ac"
        found.append(Scalar(pick, "read_voltage", named(pick), "V", ac))
    for pick in picks(form, ("keithley_sources", "keithley_meters")):
        s = pick.settings
        meter = pick.role == "keithley_meters"
        mode = getattr(s, "mode", None)
        if getattr(s, "read_v", mode in ("voltmeter", "as_is")):
            method = "meter_voltage" if meter else "measure_voltage"
            found.append(Scalar(pick, method, named(pick, "v_name", "_V"), "V", False))
        if getattr(s, "read_i", mode in ("ammeter", "as_is")):
            method = "meter_current" if meter else "measure_current"
            found.append(Scalar(pick, method, named(pick, "i_name", "_I"), "A", False))
    return found


def lockin_columns(form):
    """``{quantity: column}`` of the quantities ticked, in X, Y, R, phase order."""
    pick = form.lockin
    name = named(pick)
    ticked = [q for q in QUANTITIES if q in pick.settings.quantities]
    return {q: f"{name}_{q}" for q in ticked}


def columns(form):
    """``{column: unit}`` in order: the frequency, each source, then each reading."""
    found = {}
    if form.lockin is not None:
        found.update(frequency="Hz", detection_frequency="Hz")
    for pick in picks(form, SOURCES):
        name = source_name(form, pick)
        found[name] = found[name + "_read"] = "V"
        if pick.settings.ratio != 1.0:
            found[name + "_sample"] = "V"
    if form.lockin is not None:
        s = form.lockin.settings
        raw = "A" if form.input.startswith("I") else "V"
        for q, column in lockin_columns(form).items():
            found[column] = "deg" if q == "phase" else conversions.unit(s, raw)
        if s.conversion != "none":
            for q, column in lockin_columns(form).items():
                found[column + "_raw"] = "deg" if q == "phase" else raw
    for one in scalars(form):
        found.update(one.columns)
    return found


def against(y, x):
    """A plot as its card words it by default: ``y`` (a column or several) against ``x``."""
    ys = [y] if isinstance(y, str) else list(y)
    names = ", ".join(ys)
    return Plot(x, y, title=t(f"{names} against {x}", f"{names} in funzione di {x}"))


def plots(form):
    """A sweep draws each reading against the inner axis; a map fills a cell for each."""
    _every, inner, outer = sequence(form)
    if inner is None:
        return []  # a single point: its values go on the readings line
    named_q = lockin_columns(form) if form.lockin is not None else {}
    others = [one.name for one in scalars(form)]
    if outer is None:
        found = []
        xy = [named_q[q] for q in ("X", "Y") if q in named_q]
        if len(xy) == 2:
            found.append(against(xy, inner.name))
        else:
            found += [against(column, inner.name) for column in xy]
        found += [
            against(named_q[q], inner.name) for q in ("R", "phase") if q in named_q
        ]
        return found + [against(name, inner.name) for name in others]
    grid = {
        "xs": tuple(sorted(set(inner.levels))),
        "ys": tuple(sorted(set(outer.levels))),
    }
    found = [
        Map(inner.name, outer.name, named_q[q], scale=scale, **grid)
        for q, scale in (("R", "linear"), ("X", "symmetric"), ("phase", "linear"))
        if q in named_q
    ]
    return found + [Map(inner.name, outer.name, n, **grid) for n in others]


def layout(form):
    """Called by ``LockinMeasurement.layout``; ``form`` is its ``self``."""
    return Layout(columns(form), plots(form))
