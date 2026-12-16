"""What the three FET experiments share: the values of a sweep, with sweep back, and the walk over them."""

from decimal import Decimal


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


def legs(start, stop, step, back=False, cycles=1):
    """The values of a sweep, and with ``back`` the legs there and back, ``cycles`` times.

    A leg starts where the one before ended: its first value would repeat that one, so it is
    left out and every leg is monotonic. The way back is its own sweep, so a short last step
    falls at the other end.
    """
    there = values(start, stop, step)
    if not back:
        return there
    way_back = values(stop, start, step)
    return there + way_back[1:] + (there[1:] + way_back[1:]) * (cycles - 1)


def sets(levels, sweep, serpentine=False, walk_back=False):
    """``(stepped, swept)``: the voltages ``walk`` sets the stepper and the swept source to, in order.

    The swept source is set to each value of ``sweep`` on every line (the other way on every second
    line when ``serpentine``), and with ``walk_back`` to the start of ``sweep`` between lines.
    """
    swept = []
    for line in range(len(levels)):
        swept += sweep[::-1] if serpentine and line % 2 else sweep
        if walk_back and line < len(levels) - 1:
            swept.append(sweep[0])
    return list(levels), swept


def walk(
    run,
    stepper,
    swept,
    levels,
    sweep,
    *,
    settle,
    level_settle=0,
    serpentine=False,
    walk_back=False,
):
    """Step ``stepper`` through ``levels``; at each, set ``swept`` to the values of ``sweep``.

    Gives ``(line, level, value)`` once each point has settled, for the caller to measure and
    emit. ``serpentine`` sweeps every second line the other way; ``walk_back`` sets ``swept``
    to the start of its sweep between lines (the driver walks it there under its limits).
    """
    # --8<-- [start:walk]
    total, done = len(levels) * len(sweep), 0
    for line, level in enumerate(levels):
        stepper.set_voltage(level)
        run.sleep(level_settle)
        for value in sweep[::-1] if serpentine and line % 2 else sweep:
            swept.set_voltage(value)
            run.sleep(settle)
            yield line, level, value
            done += 1
            run.progress(done, total)
        # --8<-- [end:walk]
        if walk_back and line < len(levels) - 1:
            swept.set_voltage(sweep[0])
