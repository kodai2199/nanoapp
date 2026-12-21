"""What the run will do (plan, R8) and the summary to accept before it starts (confirm, R8)."""

import math

from pulses.checks import OTHER, both, other_levels, reading, words
from pulses.table import TableError, describe, number, text

LIMIT = 20_000  # the levels a plan sends: the form spreads longer ones evenly
LANGS = ("en", "it")


def _steps(delta, pick) -> int:
    """How many commands walking ``delta`` volts takes: none where the channel has no step."""
    step = pick.limits.get("max_step")
    return math.ceil(abs(delta) / step - 1e-9) if step else 0


def _walk(delta, pick) -> float:
    return _steps(delta, pick) * pick.limits.get("step_delay", 0.0)


def _file_walk(values, pick) -> float:
    return sum(_walk(b - a, pick) for a, b in zip(values, values[1:]))


def seconds_of(form, values, others) -> float:
    pulsed, other = getattr(form, form.pulsed), getattr(form, OTHER[form.pulsed])
    repeats = len(others)
    each = (
        form.other_wait
        + _walk(values[0], pulsed)
        + _walk(values[-1], pulsed)
        + (_file_walk(values, pulsed) if form.edges == "ramped" else 0.0)
    )
    walks = _walk(others[0], other) + _walk(others[-1], other)
    walks += sum(_walk(b - a, other) for a, b in zip(others, others[1:]))
    return repeats * (each + len(values) * form.wait) + walks


def _spread(count, total):
    """``count`` indexes of ``total``, evenly, ends kept."""
    if total <= count:
        return range(total)
    return [n * (total - 1) // (count - 1) for n in range(count)]


def plan(form):
    try:
        values = reading(form)[2]
    except TableError:
        return None
    others = other_levels(form)
    rows, total = len(values), len(values) * len(others)
    index = _spread(LIMIT, total)
    return {
        "levels": {
            form.pulsed: [values[i % rows] for i in index],
            OTHER[form.pulsed]: [others[i // rows] for i in index],
        },
        "seconds": seconds_of(form, values, others),
        "points": total,
        "rows": rows,
    }


def _time(seconds) -> dict:
    if seconds < 90:
        return text("time_s", n=round(seconds))
    if seconds < 5400:
        return text("time_min", n=round(seconds / 60))
    return text("time_h", n=both(round(seconds / 3600, 1)))


def _amps(value) -> dict:
    for unit, scale in (("A", 1), ("mA", 1e-3), ("µA", 1e-6), ("nA", 1e-9)):
        if value >= scale * 0.999:
            break
    return {lang: f"{number(value / scale)} {unit}" for lang in LANGS}


def _model(pick) -> dict:
    """`` (Keithley 2612)`` in every language, or nothing when the driver's name is not known."""
    shown = f" ({pick.model})" if pick.model else ""
    return {lang: shown for lang in LANGS}


def _switch_lines(picks) -> list[dict]:
    """One line for each switch the channels' drivers declare (any driver, by its label):
    "<label>: on for the gate, off for the drain". A channel without it says "not offered"."""
    labels = {}
    for pick in picks.values():
        for item in pick.switches.values():
            labels.setdefault(item["label"]["en"], item["label"])
    lines = []
    for name, label in labels.items():
        states = {}
        for role, pick in picks.items():
            found = next(
                (i for i in pick.switches.values() if i["label"]["en"] == name), None
            )
            states[role] = "none" if found is None else ("on" if found["on"] else "off")
        lines.append(
            text(
                "sum_switch",
                label={lang: label.get(lang, name) for lang in LANGS},
                **{role: text(f"check_{state}") for role, state in states.items()},
            )
        )
    return lines


def confirm(form):
    table, column, values = reading(form)
    pulsed, other = form.pulsed, OTHER[form.pulsed]
    picks = {"gate": form.gate, "drain": form.drain}
    others = other_levels(form)
    quantity = {"gate": "V_g", "drain": "V_ds"}
    if form.edges == "direct":
        jumps = [abs(b - a) for a, b in zip(values, values[1:])]
        edge = picks[pulsed].limits.get("max_edge")
        shown = (
            words(
                "sum_direct", pulsed, jump=both(max(jumps, default=0)), limit=both(edge)
            )
            if edge is not None
            else text("sum_direct_free", jump=both(max(jumps, default=0)))
        )
    else:
        shown = text("sum_ramped")
    lines = [
        {lang: describe(table, column, lang) for lang in LANGS},
        text(
            "sum_follows",
            V=quantity[pulsed],
            file=form.file.name,
            name=column,
            n=len(values),
            low=both(min(values)),
            high=both(max(values)),
            edges=shown,
        ),
    ]
    if form.other_use == "fixed":
        lines.append(text("sum_other_fixed", V=quantity[other], value=both(others[0])))
    else:
        lines.append(
            words(
                "sum_other_swept",
                pulsed,
                V=quantity[other],
                n=len(others),
                low=both(others[0]),
                high=both(others[-1]),
            )
        )
    lines.append(text("sum_wait", wait=both(form.other_wait)))
    lines.append(
        text(
            "sum_points",
            points=len(values) * len(others),
            time=_time(seconds_of(form, values, others)),
            wait=both(form.wait),
        )
    )
    for role in ("gate", "drain"):
        pick, current = picks[role], picks[role].limits.get("current_limit")
        shown = {
            "Role": text(f"name_{role}"),
            "channel": pick.label or pick.channel,
            "model": _model(pick),
        }
        if current is None:
            lines.append(text("sum_channel_free", **shown))
        else:
            lines.append(text("sum_channel", **shown, current=_amps(current)))
    lines += _switch_lines(picks)
    lines.append(text("sum_end"))
    return lines
