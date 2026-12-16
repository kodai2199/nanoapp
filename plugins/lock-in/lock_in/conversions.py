"""The conversions a reading may carry (R8): the old app's SignalConversions.py, same numbers.

The SR570 and the divider are typed by hand, never controlled. ``settings`` is a pick's
settings: ``conversion`` ("none", "sr570" or "voltage"), ``sensitivity`` and ``polarity``,
``multiplier``, ``voltage_zero`` and ``current_correction``.
"""

import math


def factor(settings):
    """What a voltage is multiplied by: polarity × sensitivity (SR570), or the multiplier."""
    if settings is None or settings.conversion == "none":
        return 1.0
    if settings.conversion == "sr570":
        return settings.polarity * settings.sensitivity
    return settings.multiplier


def unit(settings, raw):
    """The unit a converted reading is in: amperes after an SR570, else as read (``raw``)."""
    return "A" if settings.conversion == "sr570" else raw


def convert(settings, raw, ac=False):
    """A DC reading ``(raw − voltage zero) × factor + current correction``.

    An AC (rms) one has no sign and no offset: ``|factor| × raw``.
    """
    if settings.conversion == "none":
        return raw
    if ac:
        return abs(factor(settings)) * raw
    zero = getattr(
        settings, "voltage_zero", 0.0
    )  # a field its conversion hides is absent
    extra = getattr(settings, "current_correction", 0.0)
    return (raw - zero) * factor(settings) + extra


def convert_phasor(settings, x, y):
    """``(X, Y, R, phase in degrees)``: X and Y scaled, R and phase computed again from them.

    A negative polarity turns the phase by 180°. ``settings`` None gives the reading as it is.
    """
    scale = factor(settings)
    x, y = x * scale, y * scale
    return x, y, math.hypot(x, y), math.degrees(math.atan2(y, x))
