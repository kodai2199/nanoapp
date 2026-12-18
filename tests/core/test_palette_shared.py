"""The screen and the PNG export share one palette (M6.4 fix 78d D2)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from nanoapp import mapitem
from nanoapp_core import palette
from PySide6.QtGui import QColor

THEME = Path(__file__).parent.parent.parent / "src/nanoapp/qml/NanoApp/Theme/Theme.qml"


def _theme_hues() -> dict[bool, tuple[str, ...]]:
    text = THEME.read_text(encoding="utf-8")
    body = text[text.index("function curveColor") :]
    lists = re.findall(r"\[((?:\s*\"#[0-9a-f]{6}\",?)+)\s*\]", body)
    found = [tuple(re.findall(r"#[0-9a-f]{6}", item)) for item in lists]
    assert len(found) == 2
    return {True: found[0], False: found[1]}  # `dark ? [...] : [...]`


def test_the_themes_hues_are_the_cores() -> None:
    assert _theme_hues() == palette.CURVE_HUES


def test_the_themes_named_colours_are_the_cores() -> None:
    text = THEME.read_text(encoding="utf-8")
    body = text[text.index("function namedColor") : text.index("function seriesColor")]
    found = re.findall(r'"(\w+)": \["(#[0-9a-f]{6})", "(#[0-9a-f]{6})"\]', body)
    assert {name: (light, dark) for name, light, dark in found} == palette.NAMED


def test_the_themes_others_grey_and_rounds_are_the_cores() -> None:
    text = THEME.read_text(encoding="utf-8")
    assert f'dark ? "{palette.OTHERS[True]}" : "{palette.OTHERS[False]}"' in text
    assert f"Qt.darker(base, {palette.DARKER})" in text
    assert f"Qt.lighter(base, {palette.LIGHTER})" in text


@pytest.mark.parametrize("dark", [False, True])
def test_the_cores_rounds_are_what_qt_makes_of_them(dark: bool) -> None:
    hues = palette.CURVE_HUES[dark]
    for slot in range(len(hues), 3 * len(hues)):
        base = QColor(hues[slot % len(hues)])
        qt = base.darker(135) if slot < 2 * len(hues) else base.lighter(145)
        got = QColor(palette.curve_colour(slot, dark))
        assert (
            max(
                abs(got.red() - qt.red()),
                abs(got.green() - qt.green()),
                abs(got.blue() - qt.blue()),
            )
            <= 1
        ), slot


def test_the_maps_stops_and_empty_colours_are_the_cores() -> None:
    assert mapitem.STOPS == palette.STOPS
    assert mapitem.EMPTY == palette.EMPTY
