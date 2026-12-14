"""The logo generator: `python scripts/logo.py` (or `uv run python scripts/logo.py`).

Reads `scripts/logo.json` and writes `src/nanoapp/qml/NanoApp/Theme/LogoSpec.qml` and
`src/nanoapp/brand/{mark,mark-flat,glyph}.svg`. Standard library only, no Qt. The design is in
specs/logo.html; every value comes from the JSON file, none is written here.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGO_JSON = Path(__file__).resolve().parent / "logo.json"
BRAND_DIR = ROOT / "src" / "nanoapp" / "brand"
LOGO_SPEC_QML = ROOT / "src" / "nanoapp" / "qml" / "NanoApp" / "Theme" / "LogoSpec.qml"
MODES = ("scan", "flat", "halo")
INTROS = ("always", "first")
COLORS = ("tile", "dot", "splash", "word", "wordMuted")
GEOMETRY = (
    "box",
    "pad",
    "tileRadius",
    "litRadius",
    "unlitRadius",
    "wordSize",
    "wordSpacing",
    "wordStrongWeight",
    "wordLightWeight",
    "splashMark",
    "settleOffset",
)
TIMINGS = (
    "loaderPeriod",
    "settleMin",
    "settleMax",
    "settleDelay",
    "slideAt",
    "slideDuration",
    "letterAt",
    "letterStep",
    "letterDuration",
    "hold",
)
# The brightness each mode gives (specs/logo.html, "Brightness"); the lattice itself is in the JSON.
SCAN_LIT_RADIUS = (5.4, 1.4)  # radius = first + second * opacity
SCAN_LIT_OPACITY = (
    0.76,
    0.24,
)  # opacity = first + second * u, but 1 at both ends of the stroke
SCAN_UNLIT_OPACITY = (0.06, 0.24)
FLAT_UNLIT_OPACITY = 0.22
HALO_NEAR_OPACITY = 0.36
HALO_FAR_OPACITY = 0.10


@dataclass(frozen=True)
class Dot:
    """One dot of the lattice, in the 130-unit box."""

    x: float
    y: float
    r: float
    opacity: float
    stroke: int  # its place in the stroke order, -1 for an unlit dot


@dataclass(frozen=True)
class Logo:
    """`logo.json` as read; `palette` is the chosen palette's colours by role."""

    palette: dict[str, str]  # tile, dot, splash, word, wordMuted
    mode: str  # "scan", "flat" or "halo"
    seed: int
    grid: int
    glyph: tuple[tuple[int, int], ...]  # (column, row) in stroke order
    geometry: dict[str, float]  # box, pad, tileRadius, litRadius, unlitRadius
    font: str
    words: tuple[str, str]  # ("nano", "app")
    timings: dict[str, int]  # milliseconds, names as in LogoSpec.qml
    intro: str  # "always": the full opening every start; "first": only the first


def rng(seed: int):
    """mulberry32 on 32-bit integers, as the prototype used: a function giving floats in [0, 1)."""
    mask = 0xFFFFFFFF
    state = seed & mask

    def imul(a: int, b: int) -> int:
        return (a * b) & mask

    def draw() -> float:
        nonlocal state
        state = (state + 0x6D2B79F5) & mask
        t = imul(state ^ (state >> 15), 1 | state)
        t = ((t + imul(t ^ (t >> 7), 61 | t)) & mask) ^ t
        return ((t ^ (t >> 14)) & mask) / 4294967296

    return draw


def _number(data: dict, key: str, where: str) -> float:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{where}{key}: expected a number, found {value!r}")
    return value


def _integer(data: dict, key: str, where: str = "") -> int:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{where}{key}: expected an integer, found {value!r}")
    return value


def _text(data: dict, key: str, where: str = "") -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{where}{key}: expected a text, found {value!r}")
    return value


def _table(data: dict, key: str) -> dict:
    value = data.get(key)
    if not isinstance(value, dict):
        raise ValueError(f"{key}: expected an object, found {value!r}")
    return value


def load(path: Path = LOGO_JSON) -> Logo:
    """Read `path`; ValueError naming the key for a missing or wrong value."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"{path}: {error}") from error
    if not isinstance(data, dict):
        raise ValueError("the file must hold an object")
    palette = _table(data, "palette")
    colors = _table(palette, "colors")
    _text(palette, "name", "palette.")
    for name in COLORS:
        _text(colors, name, "palette.colors.")
    mode = _text(data, "mode")
    if mode not in MODES:
        raise ValueError(f"mode: expected one of {', '.join(MODES)}, found {mode!r}")
    grid = _integer(data, "grid")
    if grid < 2:
        raise ValueError(f"grid: expected 2 or more, found {grid}")
    glyph = data.get("glyph")
    if not isinstance(glyph, list) or not glyph:
        raise ValueError(f"glyph: expected a list of [column, row], found {glyph!r}")
    cells: list[tuple[int, int]] = []
    for cell in glyph:
        ok = (
            isinstance(cell, list)
            and len(cell) == 2
            and all(
                isinstance(n, int) and not isinstance(n, bool) and 0 <= n < grid
                for n in cell
            )
        )
        if not ok:
            raise ValueError(f"glyph: {cell!r} is not a [column, row] inside the grid")
        cells.append((cell[0], cell[1]))
    if len(set(cells)) != len(cells):
        raise ValueError("glyph: a dot appears twice")
    geometry = _table(data, "geometry")
    timings = _table(data, "timings")
    intro = _text(data, "intro")
    if intro not in INTROS:
        raise ValueError(f"intro: expected one of {', '.join(INTROS)}, found {intro!r}")
    words = data.get("words")
    if not (
        isinstance(words, list)
        and len(words) == 2
        and all(isinstance(w, str) and w for w in words)
    ):
        raise ValueError(f"words: expected two texts, found {words!r}")
    return Logo(
        palette={name: colors[name] for name in COLORS},
        mode=mode,
        seed=_integer(data, "seed"),
        grid=grid,
        glyph=tuple(cells),
        geometry={name: _number(geometry, name, "geometry.") for name in GEOMETRY},
        font=_text(data, "font"),
        words=(words[0], words[1]),
        timings={name: _integer(timings, name, "timings.") for name in TIMINGS},
        intro=intro,
    )


def dots(logo: Logo, mode: str | None = None) -> list[Dot]:
    """Every dot, row by row then column by column, in `mode` (the logo's own by default)."""
    mode = logo.mode if mode is None else mode
    if mode not in MODES:
        raise ValueError(f"mode: expected one of {', '.join(MODES)}, found {mode!r}")
    geometry = logo.geometry
    step = (geometry["box"] - 2 * geometry["pad"]) / (logo.grid - 1)
    order = {cell: index for index, cell in enumerate(logo.glyph)}
    last = len(order) - 1
    draw = rng(logo.seed)
    made: list[Dot] = []
    for row in range(logo.grid):
        for column in range(logo.grid):
            u = (
                draw()
            )  # every dot draws, lit or not, so a change of glyph moves no other dot
            x = geometry["pad"] + column * step
            y = geometry["pad"] + row * step
            index = order.get((column, row), -1)
            if mode == "scan" and index >= 0:
                opacity = (
                    1.0
                    if index in (0, last)
                    else SCAN_LIT_OPACITY[0] + SCAN_LIT_OPACITY[1] * u
                )
                radius = SCAN_LIT_RADIUS[0] + SCAN_LIT_RADIUS[1] * opacity
            elif mode == "scan":
                opacity = SCAN_UNLIT_OPACITY[0] + SCAN_UNLIT_OPACITY[1] * u
                radius = geometry["unlitRadius"]
            elif index >= 0:
                opacity, radius = 1.0, geometry["litRadius"]
            else:
                radius = geometry["unlitRadius"]
                if mode == "flat":
                    opacity = FLAT_UNLIT_OPACITY
                else:
                    near = any(
                        (column + dc, row + dr) in order
                        for dc in (-1, 0, 1)
                        for dr in (-1, 0, 1)
                    )
                    opacity = HALO_NEAR_OPACITY if near else HALO_FAR_OPACITY
            made.append(Dot(x, y, radius, opacity, index))
    return made


def _fmt(value: float) -> str:
    """A number written the same everywhere: at most 3 decimals, no trailing zeros, no "-0"."""
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def mark_svg(logo: Logo, *, tile: bool = True, mode: str | None = None) -> str:
    """The mark as SVG text, viewBox 0 0 box box. Without the tile the dots are `currentColor`."""
    box = _fmt(logo.geometry["box"])
    fill = logo.palette["dot"] if tile else "currentColor"
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {box} {box}" '
        f'width="{box}" height="{box}">',
    ]
    if tile:
        lines.append(
            f'<rect width="{box}" height="{box}" rx="{_fmt(logo.geometry["tileRadius"])}" '
            f'fill="{logo.palette["tile"]}"/>'
        )
    for d in dots(logo, mode):
        shade = "" if d.opacity == 1 else f' opacity="{_fmt(d.opacity)}"'
        lines.append(
            f'<circle cx="{_fmt(d.x)}" cy="{_fmt(d.y)}" r="{_fmt(d.r)}" fill="{fill}"{shade}/>'
        )
    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def _js_dots(found: list[Dot]) -> str:
    rows = [
        f"        {{ x: {_fmt(d.x)}, y: {_fmt(d.y)}, r: {_fmt(d.r)}, "
        f"opacity: {_fmt(d.opacity)}, stroke: {d.stroke} }}"
        for d in found
    ]
    return "[\n" + ",\n".join(rows) + "\n    ]"


def spec_qml(logo: Logo) -> str:
    """The text of LogoSpec.qml (see specs/logo.html)."""
    g = logo.geometry
    lines = [
        "pragma Singleton",
        "import QtQuick",
        "",
        "QtObject {",
    ]
    for name in COLORS:
        lines.append(f'    readonly property color {name}: "{logo.palette[name]}"')
    lines.append(
        f'    readonly property string fontFamily: "{logo.font}"  // lint-ok: font family, not text'
    )
    lines.append(
        f'    readonly property string wordStrong: "{logo.words[0]}"  // lint-ok: brand wordmark, not translated'
    )
    lines.append(
        f'    readonly property string wordLight: "{logo.words[1]}"  // lint-ok: brand wordmark, not translated'
    )
    lines.append(
        f"    readonly property int wordStrongWeight: {_fmt(g['wordStrongWeight'])}"
    )
    lines.append(
        f"    readonly property int wordLightWeight: {_fmt(g['wordLightWeight'])}"
    )
    lines.append(f"    readonly property real box: {_fmt(g['box'])}")
    lines.append(f"    readonly property int grid: {logo.grid}")
    for name in ("tileRadius", "wordSize", "wordSpacing", "splashMark", "settleOffset"):
        lines.append(f"    readonly property real {name}: {_fmt(g[name])}")
    lines.append(
        f"    readonly property bool introAlways: {str(logo.intro == 'always').lower()}"
    )
    lines.append(f"    readonly property int strokeCount: {len(logo.glyph)}")
    lines.append(f"    readonly property var dots: {_js_dots(dots(logo))}")
    lines.append(f"    readonly property var flatDots: {_js_dots(dots(logo, 'flat'))}")
    for name in TIMINGS:
        lines.append(f"    readonly property int {name}: {logo.timings[name]}")
    lines.append("}")
    return "\n".join(lines) + "\n"


def outputs(logo: Logo) -> dict[Path, str]:
    """Every generated file and its text: LogoSpec.qml and brand/mark.svg, mark-flat.svg, glyph.svg."""
    return {
        LOGO_SPEC_QML: spec_qml(logo),
        BRAND_DIR / "mark.svg": mark_svg(logo),
        BRAND_DIR / "mark-flat.svg": mark_svg(logo, mode="flat"),
        BRAND_DIR / "glyph.svg": mark_svg(logo, tile=False),
    }


if __name__ == "__main__":
    for path, text in outputs(load()).items():
        path.write_text(text, encoding="utf-8", newline="\n")
