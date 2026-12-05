"""Test experiment: the gate follows the voltages of a CSV file, for each bias value.

The file holds one number (a voltage, in V) per row; blank lines are skipped and so is a
first row that is not a number (a header). Any other row that is not a number, and any
voltage beyond +-200 V, is a problem the form shows on the file field.

``mode`` says how the gate goes from one value to the next: ``ramp`` moves straight from
value to value (the SDK walks it in steps when ``max_step`` asks), ``step`` takes each
value as a pulse from rest and sends the gate back to 0 V after reading it.
"""

import math

from nanoapp_sdk import File, Param, Plot, experiment, kinds

_MAX_VOLTS = 200.0  # V: a row beyond it is refused, whatever the instrument's own limit
_SHOWN = 3  # problems named in the message; the rest are counted


def read_column(text):
    """``(values, problems)`` of a CSV text; each problem is ``(row number, why, row)``."""
    values, problems, seen = [], [], False
    for number, row in enumerate(text.splitlines(), 1):
        row = row.strip()
        if not row:
            continue
        first, seen = not seen, True
        try:
            value = float(row)
            if not math.isfinite(value):
                raise ValueError(row)
        except ValueError:
            if not first:  # the first row may be a header
                problems.append((number, "not a number", row))
            continue
        if abs(value) > _MAX_VOLTS:
            problems.append((number, f"beyond {_MAX_VOLTS:g} V", row))
        else:
            values.append(value)
    if not values and not problems:
        problems.append((0, "no voltages", ""))
    return values, problems


def _bias_values(start, stop, points):
    if points == 1:
        return [start]
    return [start + (stop - start) * i / (points - 1) for i in range(points - 1)] + [
        stop
    ]


def _read(file):
    """``(values, problem text or None)``: an unreadable file is a problem too."""
    try:
        text = file.text
    except Exception:  # ParameterError: not UTF-8
        return [], {
            "en": f"'{file.name}' is not UTF-8 text",
            "it": f"'{file.name}' non è testo UTF-8",
        }
    values, problems = read_column(text)
    if not problems:
        return values, None
    number, why, row = problems[0]
    if number == 0:
        return values, {
            "en": f"'{file.name}' holds no voltages: one number per row",
            "it": f"'{file.name}' non contiene tensioni: un numero per riga",
        }
    more = len(problems) - 1
    named = f"row {number} ({row!r}): {why}"
    named_it = f"riga {number} ({row!r}): " + (
        "non è un numero" if why == "not a number" else f"oltre {_MAX_VOLTS:g} V"
    )
    if more:
        named += f"; {more} more"
        named_it += f"; altre {more}"
    return values, {"en": f"{file.name}, {named}", "it": f"{file.name}, {named_it}"}


# --8<-- [start:check]
def check(form):
    _, problem = _read(form.voltages)
    return {form.field("voltages"): problem} if problem else None


# --8<-- [end:check]


# --8<-- [start:summary]
def summary(form):
    values, problem = _read(form.voltages)
    name = form.voltages.name
    if problem:  # Start is off while check complains; keep the page readable
        return [problem]
    points = len(values) * form.bias_points
    return [
        {
            "en": f"Gate follows {name}: {len(values)} values from {min(values):g} to {max(values):g} V ({form.mode})",
            "it": f"Il gate segue {name}: {len(values)} valori da {min(values):g} a {max(values):g} V ({form.mode})",
        },
        {
            "en": f"Bias from {form.bias_start:g} to {form.bias_stop:g} V in {form.bias_points} values: {points} points",
            "it": f"Bias da {form.bias_start:g} a {form.bias_stop:g} V in {form.bias_points} valori: {points} punti",
        },
        {
            "en": "Both outputs are switched on, and go back to 0 V at the end",
            "it": "Entrambe le uscite vengono accese e tornano a 0 V alla fine",
        },
    ]


# --8<-- [end:summary]


# --8<-- [start:declaration]
@experiment(
    name={"en": "Pulses", "it": "Impulsi"},
    columns={"gate": "V", "bias": "V", "current": "A"},
    plots=[Plot("gate", "current", by="bias")],
    check=check,
    confirm=summary,
)
def pulses(
    run,
    gate: kinds.SourceMeter,
    bias: kinds.SourceMeter,
    voltages: File = Param(
        suffixes=(".csv",),
        max_kb=512,
        label={"en": "Gate voltages (CSV)", "it": "Tensioni del gate (CSV)"},
    ),
    mode: str = Param(
        "ramp", choices=("ramp", "step"), label={"en": "Mode", "it": "Modo"}
    ),
    bias_start: float = Param(
        0.0,
        unit="V",
        min=-200.0,
        max=200.0,
        label={"en": "Bias start", "it": "Bias iniziale"},
    ),
    bias_stop: float = Param(
        0.1,
        unit="V",
        min=-200.0,
        max=200.0,
        label={"en": "Bias stop", "it": "Bias finale"},
    ),
    bias_points: int = Param(
        3, min=1, label={"en": "Bias values", "it": "Valori di bias"}
    ),
    settle: float = Param(
        0.0, unit="s", min=0.0, label={"en": "Settle time", "it": "Attesa"}
    ),
):
    # --8<-- [end:declaration]
    values, problems = read_column(voltages.text)
    if problems:
        number, why, row = problems[0]
        raise ValueError(f"{voltages.name}: row {number} ({row!r}): {why}")
    biases = _bias_values(bias_start, bias_stop, bias_points)
    total, done = len(values) * len(biases), 0
    for volts_bias in biases:
        bias.set_voltage(volts_bias)
        for volts in values:
            gate.set_voltage(volts)
            run.sleep(settle)
            run.emit(gate=volts, bias=volts_bias, current=bias.measure_current())
            if mode == "step":
                gate.set_voltage(0.0)
            done += 1
            run.progress(done, total)
