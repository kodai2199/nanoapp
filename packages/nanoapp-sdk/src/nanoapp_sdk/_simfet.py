"""The simulated transistor behind ``testing.SimSourceMeter``: standard library only.

An organic-FET-like model with known values, so an analysis can be checked against the truth:
a square law above threshold, an exponential below it, a gate leak and a threshold that depends on
the direction of the gate sweep.

The join below threshold. With ``vov = polarity * (vg - vth)``, the saturation current is the
square law ``k * vov**2 / 2`` for ``vov >= VJ`` and ``I_j * 10 ** ((vov - VJ) / ss)`` below, where
``VJ = 2 * ss / ln(10)`` is the overdrive at which the square law's log-slope ``2 / vov`` equals the
exponential's ``ln(10) / ss``. Value and slope are continuous there, so the curve never changes
faster than one decade per ``ss`` and, above ``VJ``, it is the exact square law (extrapolating
``sqrt(I)`` to zero gives ``vth``). Below ``VJ`` the drain voltage acts through the same factor as
in the linear region with ``vov`` held at ``VJ``, so the join stays continuous in ``vds`` too.
"""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class FetModel:
    """The transistor's true values. ``polarity`` is +1 for n-type and -1 for p-type."""

    polarity: int = 1
    vth_forward: float = (
        2.5  # V, threshold on a rising gate sweep (mirrored for p-type)
    )
    vth_backward: float = 4.0  # V, on a falling sweep (hysteresis)
    ss: float = 0.45  # V/decade below threshold
    mobility: float = 0.8e-4  # m2/(V s)  (0.8 cm2/Vs)
    length: float = 10e-6  # m
    width: float = 1000e-6  # m
    cox: float = 1.15e-4  # F/m2 (11.5 nF/cm2)
    i_off: float = 1e-11  # A, off-current floor
    gate_leak: float = 1e-11  # A/V, gate current per volt of |VG|
    noise: float = 0.01  # relative noise on currents (seeded)

    @property
    def k(self):
        """The gain factor ``mobility * cox * width / length``, in A/V2."""
        return self.mobility * self.cox * self.width / self.length


def drain_current(m, vg, vds, vth):
    """The drain current at gate ``vg`` and drain ``vds`` for a threshold ``vth``, noise-free.

    ``vth`` is the threshold as a gate voltage (negative for a p-type), chosen by the caller from
    the sweep direction. The current carries the polarity's sign: for a p-type, ``vg`` and ``vds``
    are negative in use and the current is negative. A p-type mirrors the n-type exactly.
    """
    s = m.polarity
    vov = s * (vg - vth)
    v = s * vds
    sign = 1.0 if v >= 0 else -1.0
    v = abs(v)
    knee = 2.0 * m.ss / math.log(10.0)  # VJ: where the square law meets the exponential
    k = m.k
    if vov >= knee:
        veff = vov
        sat = 0.5 * k * vov * vov
    else:
        veff = knee
        sat = 0.5 * k * knee * knee * 10.0 ** ((vov - knee) / m.ss)
    # In saturation for v >= veff; in the linear region the same curve scaled to 2 v/veff - (v/veff)**2.
    shape = 1.0 if v >= veff else (2.0 - v / veff) * v / veff
    # The floor fades to zero with the drain voltage so no current flows at vds = 0.
    floor = m.i_off * min(1.0, v / knee)
    return s * sign * max(sat * shape, floor)


def gate_current(m, vg):
    """The gate's leak current at ``vg``, noise-free: ``gate_leak`` per volt, with the sign of ``vg``."""
    return m.gate_leak * vg
