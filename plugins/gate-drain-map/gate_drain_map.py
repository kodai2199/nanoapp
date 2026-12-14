"""Gate-drain map: the drain current over a grid of gate and drain voltages."""

from decimal import Decimal

from nanoapp_sdk import Map, Param, Plot, experiment, kinds

MAX_POINTS = 4_000_000


def count(start, stop, step):
    """How many values ``values`` gives, without making them."""
    span, size = abs(Decimal(str(stop)) - Decimal(str(start))), abs(Decimal(str(step)))
    whole = int(span // size)
    return whole + 1 + (span != whole * size)


def values(start, stop, step):
    """The values from ``start`` to ``stop``, included, as ``run.sweep`` gives them."""
    first, last, size = Decimal(str(start)), Decimal(str(stop)), abs(Decimal(str(step)))
    sign = 1 if last >= first else -1
    found = [first + sign * size * n for n in range(count(start, stop, step))]
    found[-1] = last
    return [float(value) for value in found]


def sizes(form):
    """The lines of the map, and the points on each."""
    return (
        count(form.vg_start, form.vg_stop, form.vg_step),
        count(form.vds_start, form.vds_stop, form.vds_step),
    )


def check_size(form):
    lines, per_line = sizes(form)
    if lines * per_line > MAX_POINTS:
        return {
            "vds_step": {
                "en": f"The map would have {lines * per_line} points ({lines} lines "
                f"of {per_line}); the most is {MAX_POINTS}",
                "it": f"La mappa avrebbe {lines * per_line} punti ({lines} linee "
                f"da {per_line}); il massimo è {MAX_POINTS}",
            }
        }


def duration(seconds):
    seconds = round(seconds)
    if seconds < 60:
        return f"{seconds} s"
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} min" + (f" {seconds} s" if seconds else "")
    return f"{minutes // 60} h {minutes % 60} min"


def preview(form):
    lines, per_line = sizes(form)
    time = duration(lines * per_line * form.settle + lines * form.line_settle)
    return [
        {
            "en": f"{lines * per_line} points on {lines} lines",
            "it": f"{lines * per_line} punti su {lines} linee",
        },
        {"en": f"Estimated time: {time}", "it": f"Tempo stimato: {time}"},
    ]


@experiment(
    name="Gate–drain map",
    columns={"vg": "V", "vds": "V", "ids": "A", "ig": "A", "line": ""},
    plots=[
        Map("vds", "vg", "ids", scale="symmetric"),
        Map("vds", "vg", "ig", scale="symmetric"),
        Plot("vds", "ids", by="vg"),
    ],
    in_name=("vg_start", "vg_stop"),
    check=check_size,
    confirm=preview,
)
def gate_drain_map(
    run,
    gate: kinds.SourceMeter,
    drain: kinds.SourceMeter,
    vg_start: float = Param(-20, unit="V", label="Gate from"),
    vg_stop: float = Param(20, unit="V", label="Gate to"),
    vg_step: float = Param(1, unit="V", min=0.001, label="Gate step"),
    vds_start: float = Param(0, unit="V", label="Drain from"),
    vds_stop: float = Param(1, unit="V", label="Drain to"),
    vds_step: float = Param(0.05, unit="V", min=0.0001, label="Drain step"),
    lines: str = Param(
        "raster",
        choices=["raster", "serpentine"],
        label="Lines",
        help="Raster sweeps the drain the same way on every line and walks it back "
        "to its start between lines; serpentine sweeps back and forth.",
    ),
    settle: float = Param(0.02, unit="s", min=0, label="Settling time"),
    line_settle: float = Param(0.5, unit="s", min=0, label="Settling time per line"),
):
    gates, drains = (
        values(vg_start, vg_stop, vg_step),
        values(vds_start, vds_stop, vds_step),
    )
    done = 0
    for line, vg in enumerate(gates):
        gate.set_voltage(vg)
        run.sleep(line_settle)
        back = lines == "serpentine" and line % 2
        for vds in reversed(drains) if back else drains:
            drain.set_voltage(vds)
            run.sleep(settle)
            run.emit(
                vg=vg,
                vds=vds,
                ids=drain.measure_current(),
                ig=gate.measure_current(),
                line=line,
            )
            done += 1
            run.progress(done, len(gates) * len(drains))
        if lines == "raster" and line < len(gates) - 1:
            drain.set_voltage(drains[0])
