"""How fast this machine runs, for the budgets of the timing tests.

A budget such as "a key press costs under 0.3 s" is written for the machine the app is made on. A
shared Windows runner measures the same work at two or three times that, and the check then says
something about the runner, not the app. `allowance()` measures a fixed loop of plain Python on the
machine at hand, once, and says how many times slower it is than on the machine the budgets were set
on (never less than 1): `budget(0.3)` is the 0.3 s of that machine, stretched to this one. The check
stays: an app that does ten times the work still fails on any machine.
"""

import functools
import time

# CPU seconds `_loop` took on the machine the budgets were set on (a laptop, Linux, Python 3.14).
REFERENCE = 0.045


def _loop() -> int:
    """A fixed amount of ordinary work: dicts, strings, sorting."""
    total = 0
    for round_ in range(200):
        rows = {f"row-{i}": (i * 7919 + round_) % 1009 for i in range(1500)}
        ordered = sorted(rows, key=rows.__getitem__)
        total += len("".join(ordered[:200])) + sum(rows.values()) % 7
    return total


@functools.cache
def allowance() -> float:
    """How many times slower than the reference machine this one is, at least 1; the best of
    three (a busy moment slows one try, not all)."""
    spent = []
    for _ in range(3):
        begun = time.process_time()
        _loop()
        spent.append(time.process_time() - begun)
    return max(1.0, min(spent) / REFERENCE)


def budget(seconds: float) -> float:
    """`seconds` as the reference machine has them, stretched to this machine."""
    return seconds * allowance()
