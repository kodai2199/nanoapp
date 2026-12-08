"""The FET methods, pure functions on arrays (numpy only).

Everything here works on the drain current's size, ``|I_D|``, and on the gate
voltage mirrored for a p-type device (``polarity``), so one method serves both
types and a sweep in either direction. Units in: SI (volts, amperes, metres,
F/m2). Units out: volts, siemens, ohms, mV/decade and cm2/Vs, as the analyses
declare them.

The tangent methods do not trust a single noisy window: the sliding fit finds
where the slope peaks, then the line is fitted again over the stretch around the
peak where the slope stays within ``BAND`` of it. On a clean curve that is the
tangent at the peak; on a noisy one it keeps the extrapolation to zero (which
magnifies a slope error by the whole overdrive) steady.
"""

from __future__ import annotations

from typing import NamedTuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

__all__ = [
    "Threshold",
    "choose_regime",
    "gm",
    "mobility_lin",
    "mobility_sat",
    "on_off",
    "polarity",
    "r_on",
    "subthreshold_swing",
    "threshold_linear",
    "threshold_saturation",
]

BAND = 0.9  # a tangent is fitted where the slope is at least this part of its peak
M2_TO_CM2 = 1e4


class Threshold(NamedTuple):
    """A threshold read off a tangent: all voltages as the device sees them.

    ``vth`` threshold, ``vext`` where the tangent meets zero, ``slope`` the
    tangent's slope (``gm_max`` in S for ``|I_D|``, in A^0.5/V for ``sqrt|I_D|``)
    and ``vg_peak`` the gate voltage the slope peaks at.
    """

    vth: float
    vext: float
    slope: float
    vg_peak: float


def _floats(values):
    return np.asarray(values, dtype=float)


def polarity(vg, ids) -> int:
    """+1 for an n-type device, -1 for a p-type: the sign of V_G at the largest |I_D|."""
    vg, ids = _floats(vg), _floats(ids)
    good = np.isfinite(vg) & np.isfinite(ids)
    if not good.any():
        return 1
    vg, ids = vg[good], ids[good]
    return -1 if vg[np.argmax(np.abs(ids))] < 0 else 1


def _curve(vg, ids, sign):
    """``(x, y)``: the gate mirrored by ``sign`` and sorted up, and ``|I_D|``; no bad points."""
    vg, ids = _floats(vg), _floats(ids)
    good = np.isfinite(vg) & np.isfinite(ids)
    x, y = sign * vg[good], np.abs(ids[good])
    order = np.argsort(x, kind="stable")
    return x[order], y[order]


def _sign(vg, ids, sign):
    return polarity(vg, ids) if sign is None else sign


def _width(n, window, least=3):
    """The window length for ``n`` points: ``window`` or all there are; 0 under ``least``."""
    width = min(int(window), n)
    return width if width >= least else 0


def _fits(x, y, width):
    """Least-squares line over each run of ``width`` points: ``(slope, intercept)`` arrays."""
    xs, ys = sliding_window_view(x, width), sliding_window_view(y, width)
    xm, ym = xs.mean(axis=1), ys.mean(axis=1)
    dx = xs - xm[:, None]
    sxx = (dx * dx).sum(axis=1)
    sxy = (dx * (ys - ym[:, None])).sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        slope = np.where(sxx > 0, sxy / sxx, np.nan)
    return slope, ym - slope * xm


def _line(x, y):
    """Least-squares ``(slope, intercept)`` through all points."""
    xm, ym = x.mean(), y.mean()
    dx = x - xm
    sxx = float((dx * dx).sum())
    if sxx <= 0:
        return np.nan, np.nan
    slope = float((dx * (y - ym)).sum()) / sxx
    return slope, ym - slope * xm


def gm(vg, ids, window=5, polarity=None):
    """``gm = d|I_D|/dV_G`` at every point, in S: a straight line fitted over a sliding window.

    Returns an array in the order of the input. The window is ``window``
    points around the point (kept inside the sweep at its ends); with fewer
    than three usable points the result is NaN. For a p-type device ``V_G``
    is mirrored, so ``gm`` is positive where the device turns on.
    """
    sign = _sign(vg, ids, polarity)
    vg, ids = _floats(vg), _floats(ids)
    out = np.full(len(vg), np.nan)
    good = np.flatnonzero(np.isfinite(vg) & np.isfinite(ids))
    x, y = sign * vg[good], np.abs(ids[good])
    order = np.argsort(x, kind="stable")
    x, y = x[order], y[order]
    width = _width(len(x), window)
    if not width:
        return out
    slope, _ = _fits(x, y, width)
    start = np.clip(np.arange(len(x)) - width // 2, 0, len(x) - width)
    out[good[order]] = slope[start]
    return out


def _tangent(x, y, window, band=BAND):
    """The tangent at the steepest part of ``y(x)``: ``(slope, x_intercept, x_centre)`` or None.

    ``x`` rises. Slopes come from a sliding fit over a span of at least
    ``window`` points, longer on a long sweep (an eighth of it) so that noise
    cannot pick the peak. The line is fitted over the points around the peak
    whose span slope stays within ``band`` of the peak's; the stretch is then
    judged again against the fitted slope, which noise has not pushed up the way
    it does the single best window. ``x_centre`` is the middle of that stretch.
    """
    width = _width(len(x), window)
    if not width:
        return None
    span = min(len(x), max(width, len(x) // 8))
    slope, _ = _fits(x, y, span)
    peak = int(np.argmax(np.where(np.isfinite(slope), slope, -np.inf)))
    if not slope[peak] > 0:
        return None
    half = span // 2
    reference, found = slope[peak], None
    for _ in range(3):
        keep = slope >= band * reference  # nan compares False
        low = high = peak
        while low > 0 and keep[low - 1]:
            low -= 1
        while high < len(slope) - 1 and keep[high + 1]:
            high += 1
        first = max(0, low + half - width // 2)  # the centres of those windows, widened
        last = min(len(x) - 1, high + half + width // 2)
        m, c = _line(x[first : last + 1], y[first : last + 1])
        if not (np.isfinite(m) and m > 0):
            break
        found, reference = (m, -c / m, float((x[first] + x[last]) / 2)), m
    return found


def threshold_linear(vg, ids, vds=None, window=5, polarity=None):
    """V_th in the linear regime: the tangent at the largest ``gm`` meets zero at V_ext.

    ``V_th = V_ext - |V_DS|/2``, NaN when ``vds`` is None. Returns a
    ``Threshold`` (``slope`` is the largest ``gm``, in S) or None when the sweep
    is too short or flat.
    """
    sign = _sign(vg, ids, polarity)
    x, y = _curve(vg, ids, sign)
    found = _tangent(x, y, window)
    if found is None:
        return None
    slope, ext, peak = found
    vth = float("nan") if vds is None else sign * (ext - abs(vds) / 2)
    return Threshold(vth, sign * ext, slope, sign * peak)


def threshold_saturation(vg, ids, window=5, polarity=None):
    """V_th in saturation: the tangent of ``sqrt|I_D|`` at its largest slope meets zero.

    Returns a ``Threshold`` (``slope`` in A^0.5/V, ``vext`` equal to ``vth``) or
    None when the sweep is too short or flat.
    """
    sign = _sign(vg, ids, polarity)
    x, y = _curve(vg, ids, sign)
    found = _tangent(x, np.sqrt(y), window)
    if found is None:
        return None
    slope, ext, peak = found
    return Threshold(sign * ext, sign * ext, slope, sign * peak)


def choose_regime(linear, vds):
    """ "linear" when ``|V_DS| < |V_G(gm_max) - V_ext|``, else "saturation".

    ``linear`` is ``threshold_linear``'s result; with it missing or ``vds``
    unknown there is nothing to compare and the answer is "saturation".
    """
    if linear is None or vds is None or not np.isfinite(vds):
        return "saturation"
    return "linear" if abs(vds) < abs(linear.vg_peak - linear.vext) else "saturation"


def subthreshold_swing(vg, ids, vth, window=5, polarity=None):
    """The subthreshold swing in mV/decade, NaN when the sweep does not show one.

    The smallest ``dV_G/d log10|I_D|`` over a sliding window of the points
    between ten times the off current and ``vth``.
    """
    sign = _sign(vg, ids, polarity)
    x, y = _curve(vg, ids, sign)
    if len(x) < 2 or not np.isfinite(vth):
        return float("nan")
    _, _, i_off = on_off(ids)
    keep = (y >= 10 * i_off) & (x <= sign * vth) & (y > 0)
    x, y = x[keep], np.log10(y[keep])
    width = _width(len(x), window, least=2)  # a coarse sweep may show only two points
    if not width:
        return float("nan")
    slope, _ = _fits(y, x, width)  # dV_G / dlog10|I_D|
    slope = slope[np.isfinite(slope) & (slope > 0)]
    return float(slope.min()) * 1e3 if len(slope) else float("nan")


def on_off(ids):
    """``(on_off, i_on, i_off)``: the largest ``|I_D|``, the median of the lowest tenth, their ratio."""
    ids = _floats(ids)
    size = np.sort(np.abs(ids[np.isfinite(ids)]))
    if not len(size):
        nan = float("nan")
        return nan, nan, nan
    i_on = float(size[-1])
    i_off = float(np.median(size[: max(1, len(size) // 10)]))
    ratio = i_on / i_off if i_off > 0 else float("nan")
    return ratio, i_on, i_off


def _geometry(*values):
    return all(v is not None and np.isfinite(v) and v > 0 for v in values)


def mobility_lin(gm_max, vds, length, width, cox):
    """``L / (W C_ox |V_DS|) * gm``, in cm2/Vs; NaN when anything is missing."""
    if not _geometry(length, width, cox, gm_max, abs(vds) if vds is not None else None):
        return float("nan")
    return length / (width * cox * abs(vds)) * gm_max * M2_TO_CM2


def mobility_sat(slope, length, width, cox):
    """``2L / (W C_ox) * (d sqrt|I_D| / dV_G)^2``, in cm2/Vs; NaN when anything is missing."""
    if not _geometry(length, width, cox, slope):
        return float("nan")
    return 2 * length / (width * cox) * slope * slope * M2_TO_CM2


def r_on(vds, ids, fraction=0.1):
    """The on resistance in ohm: the inverse slope of ``I_D(V_DS)`` over its first ``fraction``.

    The first part is the stretch within ``fraction`` of the sweep's ``V_DS``
    range from the point nearest zero. With five points or more a parabola is
    fitted and its slope taken at that start (the curve bends even there), else
    a straight line. NaN when the slope is not there.
    """
    vds, ids = _floats(vds), _floats(ids)
    good = np.isfinite(vds) & np.isfinite(ids)
    vds, ids = vds[good], ids[good]
    if len(vds) < 2:
        return float("nan")
    start = vds[np.argmin(np.abs(vds))]
    near = np.abs(vds - start) <= fraction * (vds.max() - vds.min()) * (1 + 1e-9)
    x, y = vds[near] - start, ids[near]
    if len(x) < 2 or np.ptp(x) == 0:
        return float("nan")
    slope = np.polyfit(x, y, 2 if len(x) >= 5 else 1)[-2]
    return float(abs(1 / slope)) if np.isfinite(slope) and slope != 0 else float("nan")
