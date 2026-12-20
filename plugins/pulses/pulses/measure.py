"""The pulses run (R5): check every level, walk to the first row of each repeat, then one point per
row. Every wait is ``run.sleep``, so Stop acts there, and between the steps of a walk."""

import math

from nanoapp_sdk import LimitError

from pulses import checks
from pulses.table import number

OVERRANGE = (
    9.9e37  # A or V: what an instrument answers when a reading is out of its range
)


def read(value, what):
    """``value`` as a reading; a non-finite or overrange one stops the run (U13)."""
    if not math.isfinite(value) or abs(value) >= OVERRANGE:
        raise LimitError(
            f"{what} read {value:g}: overrange or not a number; run stopped"
        )
    return value


def levels_ok(pulsed, other, values, others):
    """Ask each channel's driver about every level it will get, and 0 V, before any output (P4)."""
    for source, levels in ((pulsed, values), (other, others)):
        for level in sorted({0.0, *levels}):
            source.check_level(level)


def measure(form, run):
    table, column, values = checks.reading(form)
    others = checks.other_levels(form)
    pulsed, other = getattr(form, form.pulsed), getattr(form, checks.OTHER[form.pulsed])
    gate_pulsed = form.pulsed == "gate"
    levels_ok(pulsed, other, values, others)
    text = f"Pulsed channel: {form.pulsed}; file {form.file.name}, column {column}, {len(values)} rows"
    if (
        table.format == "csv"
    ):  # Feather and Parquet have no header row, delimiter or decimal mark
        text += f"; header row {'yes' if table.header else 'no'}, delimiter {form.delimiter}, decimal mark '{form.decimal}'"
    run.log(text)
    run.log(  # the kind offers voltage sources only, and no output switch to read
        "Start: "
        + ", ".join(
            f"{name} voltage source at {number(source.measure_voltage())} V"
            for name, source in (("gate", form.gate), ("drain", form.drain))
        )
    )
    total, done = len(values) * len(others), 0
    for repeat, level in enumerate(others, 1):
        run.log(
            f"Repeat {repeat} of {len(others)} · {number(level)} V on the {checks.OTHER[form.pulsed]}"
        )
        pulsed.set_voltage(0.0)
        other.set_voltage(level)
        run.sleep(form.other_wait)
        # --8<-- [start:jump]
        for row, value in enumerate(values, 1):
            if row == 1 or form.edges == "ramped":
                pulsed.set_voltage(value)
            else:
                pulsed.jump(value)
            # --8<-- [end:jump]
            t_set = run.elapsed()
            run.sleep(form.wait)
            vg_read, vds_read = (
                form.gate.measure_voltage(),
                form.drain.measure_voltage(),
            )
            ids, ig = form.drain.measure_current(), form.gate.measure_current()
            done += 1
            run.emit(
                point=done,
                repeat=repeat,
                row=row,
                vg=value if gate_pulsed else level,
                vds=level if gate_pulsed else value,
                vg_read=read(vg_read, "the gate voltage"),
                vds_read=read(vds_read, "the drain voltage"),
                ids=read(ids, "the drain current"),
                ig=read(ig, "the gate current"),
                t_set=t_set,
            )
            run.progress(done, total)
