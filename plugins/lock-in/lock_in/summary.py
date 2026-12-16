"""What the run will do (``plan``, R10) and the lines before it starts (``confirm``)."""

from lock_in.axes import (
    ROLES,
    named,
    picks,
    points_and_seconds,
    run_levels,
    sequence,
    source_name,
)
from lock_in.texts import t


def plan(form):
    points, seconds = points_and_seconds(form)
    return {"levels": run_levels(form), "seconds": seconds, "points": points}


def confirm(form):
    every, inner, outer = sequence(form)
    points, _ = points_and_seconds(form)
    lines = [_sequence(form, inner, outer, points)]
    for pick in picks(form, ("sine", "aux", "keithley_sources")):
        lines += _source(form, pick)
    lines.append(_reference(form))
    lines += _readings(form)
    return lines


def _sequence(form, inner, outer, points):
    if inner is None:
        return t("Single point", "Punto singolo")
    if outer is None:
        return t(f"1D sweep: {points} points", f"Sweep 1D: {points} punti")
    n, rows = len(inner.levels), len(outer.levels)
    return t(
        f"Serpentine map: {n} × {rows} = {points} points",
        f"Mappa a serpentina: {n} × {rows} = {points} punti",
    )


def _range(axis, unit):
    first, last = axis.levels[0], axis.levels[-1]
    n = len(axis.levels)
    if axis.use == "fixed":
        return t(f"fixed {first:g} {unit}", f"fisso {first:g} {unit}")
    side = {
        "inner": ("Inner axis", "asse interno"),
        "outer": ("Outer axis", "asse esterno"),
    }
    en, it = side[axis.use]
    return t(
        f"{first:g} to {last:g} {unit} in {n} points ({en})",
        f"da {first:g} a {last:g} {unit} in {n} punti ({it})",
    )


def _source(form, pick):
    s = pick.settings
    axis = next(a for a in sequence(form)[0] if a.key == pick.field())
    when = _range(axis, "V")
    end = (
        t("to 0 V", "a 0 V")
        if pick.at_end == "zero"
        else t("left on", "lasciata accesa")
    )
    name = source_name(form, pick)
    lines = [
        t(
            f"{name}: {when['en']}, at the end {end['en']}",
            f"{name}: {when['it']}, alla fine {end['it']}",
        )
    ]
    if s.ratio != 1.0:
        lines.append(
            t(
                f"{name}: Sample voltage = source voltage × {s.ratio:g}",
                f"{name}: Tensione sul campione = tensione della sorgente × {s.ratio:g}",
            )
        )
    return lines


def _reference(form):
    if form.lockin is None:
        return t(
            "No lock-in picked: the reference is not used",
            "Nessun lock-in scelto: il riferimento non è usato",
        )
    r = form.reference
    freq = next(a for a in sequence(form)[0] if a.key == "frequency")
    rest_en = f"harmonic {r.harmonic}, input {r.input}, time constant {r.time_constant:g} s, slope {r.slope} dB/oct"
    rest_it = f"armonica {r.harmonic}, ingresso {r.input}, costante di tempo {r.time_constant:g} s, pendenza {r.slope} dB/oct"
    if freq.use == "fixed":
        return t(
            f"Reference: {freq.levels[0]:g} Hz, {rest_en}",
            f"Riferimento: {freq.levels[0]:g} Hz, {rest_it}",
        )
    where = _range(freq, "Hz")
    return t(
        f"Reference: frequency {where['en']}, {rest_en}",
        f"Riferimento: frequenza {where['it']}, {rest_it}",
    )


def _readings(form):
    names, lines = [], []
    for pick in picks(form, ROLES):
        s = pick.settings
        if pick.role == "lockin":
            names.append(f"{named(pick)} ({', '.join(s.quantities)})")
        elif pick.role in ("aux_in", "multimeters"):
            names.append(named(pick))
        elif pick.role == "keithley_sources":
            names += [named(pick, f"{x}_name", f"_{x.upper()}") for x in "vi"
                      if getattr(s, f"read_{x}")]  # fmt: skip
        elif pick.role == "keithley_meters":
            mode = s.mode
            if mode in ("voltmeter", "as_is"):
                names.append(named(pick, "v_name", "_V"))
            if mode in ("ammeter", "as_is"):
                names.append(named(pick, "i_name", "_I"))
        if pick.role == "multimeters":
            lines.append(_multimeter(pick))
        conversion = _conversion(pick)
        if conversion:
            lines.append(conversion)
    if names:
        lines.insert(
            0, t("Readings: " + "; ".join(names), "Letture: " + "; ".join(names))
        )
    return lines


def _multimeter(pick):
    s = pick.settings
    name = named(pick)
    if s.mode == "dc":
        return t(
            f"{name}: DC voltage, NPLC {s.nplc:g}",
            f"{name}: tensione DC, NPLC {s.nplc:g}",
        )
    return t(
        f"{name}: AC voltage, bandwidth {s.bandwidth:g} Hz",
        f"{name}: tensione AC, banda {s.bandwidth:g} Hz",
    )


def _conversion(pick):
    s = pick.settings
    kind = getattr(s, "conversion", "none")
    if kind == "none":
        return None
    name = (
        named(pick, "v_name", "_V")
        if pick.role in ("keithley_sources", "keithley_meters")
        else named(pick)
    )
    if kind == "sr570":
        how = f"SR570 {s.sensitivity:g} A/V, polarity {s.polarity:+d}"
        how_it = f"SR570 {s.sensitivity:g} A/V, polarità {s.polarity:+d}"
    else:
        how = how_it = f"voltage × {s.multiplier:g}"
        how_it = f"tensione × {s.multiplier:g}"
    return t(
        f"{name}: {how}; the raw and the converted reading are both kept",
        f"{name}: {how_it}; la lettura grezza e quella convertita sono entrambe salvate",
    )
