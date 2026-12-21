"""The colours of curves and maps, drawn alike on the screen and in the PNG export (M6.4).

The app's `Theme.curveColor`, `nanoapp.mapitem` and the PNG export all take their values from here
(`tests/core/test_palette_shared.py` holds the app's QML literals to it). Plain data and a little
arithmetic: no Qt, no matplotlib.
"""

from __future__ import annotations

import colorsys
from collections.abc import Mapping, Sequence

# Eight hues apart, per theme; past eight the same hues come again darker, then lighter.
CURVE_HUES = {
    False: (
        "#2563eb",
        "#e8590c",
        "#12926a",
        "#8b3fd9",
        "#d6336c",
        "#0c8fa8",
        "#a87a00",
        "#5f9a0a",
    ),
    True: (
        "#5b8cff",
        "#ff9248",
        "#3ddc97",
        "#c08bff",
        "#ff7ab0",
        "#4fd1e8",
        "#e6c229",
        "#a3e635",
    ),
}
# A family's folded "others" curve.
OTHERS = {False: "#7d8799", True: "#8a94a6"}
# `Qt.darker(hue, 1.35)` in the second round, `Qt.lighter(hue, 1.45)` from the third.
DARKER = 1.35
LIGHTER = 1.45

# Viridis at 0, 1/8 .. 1: the linear and the log colour scale.
VIRIDIS = (
    "#440154",
    "#472d7b",
    "#3b528b",
    "#2c728e",
    "#21908c",
    "#27ad81",
    "#5dc863",
    "#aadc32",
    "#fde725",
)
# Blue, grey, red, evenly: the symmetric scale, zero in the middle.
DIVERGING = ("#1f4e9c", "#6fa3d8", "#dcdad4", "#e8896b", "#a8201a")
STOPS = {"linear": VIRIDIS, "log": VIRIDIS, "symmetric": DIVERGING}
# A cell with no value yet: the card's sunken surface, light and dark.
EMPTY = {False: "#f2f4f7", True: "#0b0e14"}


def _hex(rgb: tuple[float, float, float]) -> str:
    return "#" + "".join(f"{round(max(0.0, min(1.0, c)) * 255):02x}" for c in rgb)


def _shade(colour: str, factor: float) -> str:
    """`colour` darker (`factor` above 1) or lighter (below 1) as Qt does it: value in HSV,
    saturation giving way once value is at its top."""
    r, g, b = (int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    v *= factor
    if v > 1.0:
        s = max(0.0, s - (v - 1.0))
        v = 1.0
    return _hex(colorsys.hsv_to_rgb(h, s, v))


def curve_colour(slot: int, dark: bool = False) -> str:
    """The colour of curve number `slot` of a plot with several, `#rrggbb`; -1 is "others"."""
    if slot < 0:
        return OTHERS[dark]
    hues = CURVE_HUES[dark]
    base = hues[slot % len(hues)]
    round_ = slot // len(hues)
    if round_ == 0:
        return base
    return _shade(base, 1 / DARKER) if round_ == 1 else _shade(base, LIGHTER)


# The names an author may give a curve: (light, dark) shade of each, from the hues above.
NAMED = {
    "blue": (CURVE_HUES[False][0], CURVE_HUES[True][0]),
    "green": (CURVE_HUES[False][2], CURVE_HUES[True][2]),
    "red": ("#d92d20", "#ff6b5e"),
    "orange": (CURVE_HUES[False][1], CURVE_HUES[True][1]),
    "purple": (CURVE_HUES[False][3], CURVE_HUES[True][3]),
    "grey": (OTHERS[False], OTHERS[True]),
}


def named(name: str, dark: bool = False) -> str:
    """The shade of the palette colour ``name`` in the light or dark theme, ``#rrggbb``."""
    return NAMED[name][dark]


RIGHT = ("green", "orange", "purple", "red", "grey")  # the right axis, none named
TONE, TONES = 0.13, 8
# Neighbouring series take shades 2 to 4 steps apart, so a family's first few tell apart at a glance.
TONE_ORDER = (0, 4, 2, 6, 1, 5, 3, 7)


def hue(
    colors: Mapping[str, str], y2: Sequence[str], y: str, right: bool, family: bool
) -> str:
    """The named colour of ``y``: the author's, the right axis' own, a family's blue, or ""."""
    if colors.get(y):
        return colors[y]
    if right:
        return RIGHT[y2.index(y) % len(RIGHT)]
    return "blue" if family and y2 else ""


def _mixed(colour: str, toward: float, share: float) -> str:
    """`colour` moved `share` of the way to grey level `toward` (0 black, 1 white), `#rrggbb`."""
    rgb = (int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
    return _hex(tuple(c + (toward - c) * share for c in rgb))


def tinted(name: str, tone: int = 0) -> tuple[str, str]:
    """The (light, dark) shades of ``name`` for a family's value ``tone``, away from the card so
    every shade keeps its contrast: darker on the light theme, lighter (toward white) on the dark
    one; past TONES values they come round again."""
    step = TONE_ORDER[tone % TONES]
    light, dark = NAMED[name]
    return _mixed(light, 0.0, TONE * step), _mixed(dark, 1.0, TONE * step)


# Each later cycle of a sweep drawn there and back is this much lighter than the one before.
CYCLE_LIGHTER = 1.2


def cycle_colour(colour: str, cycle: int) -> str:
    """The shade of ``colour`` for sweep cycle ``cycle`` (1 first): the colour itself,
    then lighter and lighter, so the cycles of one curve stay apart."""
    return colour if cycle <= 1 else _shade(colour, CYCLE_LIGHTER ** (cycle - 1))
