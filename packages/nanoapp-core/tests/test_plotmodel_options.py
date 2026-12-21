"""The plot options set read into one `PlotOptions` value (M9.2 P10), and the named colours."""

from __future__ import annotations

import re

import pytest
from nanoapp_core import palette
from nanoapp_core.plotmodel import PlotOptions, RefLine, plot_spec

NAMES = ("blue", "green", "red", "orange", "purple", "grey")


def test_every_option_read():
    spec = plot_spec(
        {
            "x": "point",
            "y": "vg",
            "y2": ["ids"],
            "last": 300,
            "title": {"en": "Gate", "it": "Gate"},
            "x_title": "Point",
            "y_title": "Vg",
            "y2_title": "Ids",
            "x_range": [0, 10],
            "y_range": [-5, 5],
            "y2_range": [1, 2],
            "style": "both",
            "colors": {"vg": "blue", "ids": "green"},
            "lines": [{"y": 0}, {"x": 1.5, "label": "V_th"}],
            "start": {"last": True, "log_y": True},
            "log_y": True,
        }
    )
    assert spec.log_y
    assert spec.options == PlotOptions(
        y2=("ids",),
        last=300,
        title={"en": "Gate", "it": "Gate"},
        x_title="Point",
        y_title="Vg",
        y2_title="Ids",
        x_range=(0, 10),
        y_range=(-5, 5),
        y2_range=(1, 2),
        style="both",
        colors={"vg": "blue", "ids": "green"},
        lines=(RefLine(None, 0, None), RefLine(1.5, None, "V_th")),
        start={"last": True, "log_y": True},
    )


def test_defaults_as_today():
    assert PlotOptions() == PlotOptions(
        y2=(), last=None, style="line", colors={}, lines=(), start={}
    )
    for plot in (["x", "y"], ("x", "y"), {"x": "x", "y": "y"}, {"x": "x", "y": ["y"]}):
        assert plot_spec(plot).options == PlotOptions()


def test_named_colours_both_themes():
    for dark in (False, True):
        shades = [palette.named(name, dark) for name in NAMES]
        assert all(re.fullmatch(r"#[0-9a-f]{6}", shade) for shade in shades)
        assert len(set(shades)) == 6
    for name in NAMES:
        assert palette.named(name, False) != palette.named(name, True)
    assert palette.named("blue", False) == palette.curve_colour(0, False)
    with pytest.raises(KeyError):
        palette.named("pink", False)


def test_a_single_y2_string_is_one_column():
    assert plot_spec({"x": "x", "y": "y", "y2": "ids"}).options.y2 == ("ids",)


@pytest.mark.parametrize(
    "bad", [{"lines": 5}, {"y_range": 5}, {"colors": [1]}, {"y2": 5}, {"start": 3}]
)
def test_malformed_options_are_no_plot(bad):
    assert plot_spec({"x": "x", "y": "y", **bad}) is None


def test_a_familys_shades_differ_and_come_round_after_eight() -> None:
    for name, base in palette.NAMED.items():
        shades = [palette.tinted(name, n) for n in range(palette.TONES)]
        assert (
            shades[0] == base and palette.tinted(name, palette.TONES + 3) == shades[3]
        )
        assert sorted(palette.TONE_ORDER) == list(range(palette.TONES))
        for theme in (0, 1):  # in each theme: all apart, none gone white
            found = {pair[theme] for pair in shades}
            assert len(found) == palette.TONES and "#ffffff" not in found


def _luminance(colour: str) -> float:
    def lin(v: int) -> float:
        c = v / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (lin(int(colour[i : i + 2], 16)) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a: str, b: str) -> float:
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_every_shade_of_a_family_reads_on_its_card_and_neighbours_differ() -> None:
    """Shades go away from the card (darker on light, lighter on dark): every one keeps 3:1
    against the card of its theme, and neighbours are at least 30 apart in RGB."""
    cards = ("#ffffff", "#111620")  # Theme.surfaceCard, light and dark
    for name in palette.NAMED:
        for theme, card in enumerate(cards):
            shades = [palette.tinted(name, n)[theme] for n in range(palette.TONES)]
            for shade in shades:
                assert _contrast(shade, card) >= 3.0, (name, theme, shade)
            for a, b in zip(shades, shades[1:]):
                gap = (
                    sum(
                        (int(a[i : i + 2], 16) - int(b[i : i + 2], 16)) ** 2
                        for i in (1, 3, 5)
                    )
                    ** 0.5
                )
                assert gap >= 30, (name, theme, a, b)
