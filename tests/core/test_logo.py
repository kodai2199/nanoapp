"""The logo's single source (`logo.json`) and what `nanoapp.logo` makes from it."""

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from nanoapp import logo

STROKE = [
    (0, 4),
    (0, 3),
    (0, 2),
    (0, 1),
    (1, 1),
    (2, 1),
    (3, 1),
    (4, 2),
    (4, 3),
    (4, 4),
]


def test_the_source_holds_the_chosen_design() -> None:
    found = logo.load()
    assert (found.mode, found.seed, found.grid, found.font) == (
        "scan",
        7,
        5,
        "Space Grotesk",
    )
    assert list(found.glyph) == STROKE
    assert found.palette == {
        "tile": "#12151c",
        "dot": "#5eead4",
        "splash": "#0a0c11",
        "word": "#e8ecf2",
        "wordMuted": "#8b95a5",
    }
    assert found.words == ("nano", "app")


def test_the_generator_is_mulberry32() -> None:
    draw = logo.rng(7)
    first = [draw() for _ in range(3)]
    assert all(0 <= u < 1 for u in first)
    again = logo.rng(7)
    assert [again() for _ in range(3)] == first
    assert logo.rng(8)() != first[0]


def test_scan_dots_follow_the_spec() -> None:
    found = logo.load()
    every = logo.dots(found)
    assert len(every) == 25
    lit = sorted((d for d in every if d.stroke >= 0), key=lambda d: d.stroke)
    assert [(round((d.x - 25) / 20), round((d.y - 25) / 20)) for d in lit] == STROKE
    assert lit[0].opacity == lit[-1].opacity == 1
    for d in lit:
        assert 0.76 <= d.opacity <= 1
        assert d.r == pytest.approx(5.4 + 1.4 * d.opacity)
    for d in every:
        if d.stroke < 0:
            assert 0.06 <= d.opacity < 0.30
            assert d.r == 4
    assert logo.dots(found) == every  # the same every time


def test_flat_and_halo() -> None:
    found = logo.load()
    flat = logo.dots(found, "flat")
    assert {d.opacity for d in flat if d.stroke >= 0} == {1}
    assert {d.opacity for d in flat if d.stroke < 0} == {0.22}
    halo = {
        (round((d.x - 25) / 20), round((d.y - 25) / 20)): d
        for d in logo.dots(found, "halo")
    }
    assert halo[(4, 1)].opacity == 0.36  # beside the arch
    assert halo[(2, 3)].opacity == 0.10  # inside the n, two steps from any lit dot


def test_a_wrong_source_names_the_key(tmp_path: Path) -> None:
    data = json.loads(logo.LOGO_JSON.read_text(encoding="utf-8"))
    data["seed"] = "seven"
    bad = tmp_path / "logo.json"
    bad.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="seed"):
        logo.load(bad)


def test_the_svgs_parse_and_hold_every_dot() -> None:
    found = logo.load()
    ns = "{http://www.w3.org/2000/svg}"
    for kwargs, tile in (
        ({}, True),
        ({"mode": "flat"}, True),
        ({"tile": False}, False),
    ):
        root = ET.fromstring(logo.mark_svg(found, **kwargs))
        assert root.get("viewBox") == "0 0 130 130"
        assert len(root.findall(f".//{ns}circle")) == 25
        assert (root.find(f".//{ns}rect") is not None) is tile
    assert "currentColor" in logo.mark_svg(found, tile=False)


def test_the_qml_singleton_holds_the_values() -> None:
    text = logo.spec_qml(logo.load())
    assert text.startswith("pragma Singleton")
    for name in (
        "tile",
        "dot",
        "splash",
        "word",
        "wordMuted",
        "fontFamily",
        "dots",
        "loaderPeriod",
    ):
        assert "property" in text and f" {name}:" in text


def test_the_generated_files_are_current() -> None:
    """The SVGs and LogoSpec.qml in the tree are what `logo.json` makes (the generator that
    writes them lives on the branch `logo-generator`)."""
    for path, text in logo.outputs(logo.load()).items():
        on_disk = path.read_bytes().replace(
            b"\r\n", b"\n"
        )  # a checkout may convert endings
        assert on_disk == text.encode("utf-8"), f"{path.name} is out of date"


def test_intro_is_always_or_first(tmp_path: Path) -> None:
    assert logo.load().intro == "always"
    assert "readonly property bool introAlways: true" in logo.spec_qml(logo.load())
    data = json.loads(logo.LOGO_JSON.read_text(encoding="utf-8"))
    data["intro"] = "sometimes"
    bad = tmp_path / "logo.json"
    bad.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="intro"):
        logo.load(bad)
