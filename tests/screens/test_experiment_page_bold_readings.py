"""The instruments card sets its numbers apart: each reading's number is bold, the words around it
(set, measured, X, Phase), the dots between readings and the units stay regular. Drawn on the page
in the real window, on the fake bench, in English and Italian, at the default size and at 960x600."""

from __future__ import annotations

import html
import re
from typing import Any

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage
from tools.fakes import bench as bench_fake
from tools.fakes import run as run_fake

from nanoapp_core.live.views import ReadingView
from tests.harness.page import open_page, open_run
from tests.harness.experiments import ExperimentsScreen, Make

pytest_plugins = (
    "tests.bridges_support",
    "tests.harness.bench",
    "tests.harness.experiments",
)

SIZES = [(1400, 800), (960, 600)]
BOLD = re.compile(r"<b>(.*?)</b>")
NUMBER = re.compile(r"[−-]?\d[\d.,]*")


def switch(screen: ExperimentsScreen, language: str) -> None:
    if language != "en":
        screen.handle("shell.nav.languageSwitch").activated.emit(language)
        screen.wait(
            lambda: screen.shown.bridges.language.snapshot["language"] == language,
            language,
        )
    screen.shown.settle()


def gate_at(volts: float) -> object:
    gate = bench_fake.role(
        "gate",
        "smu1:a",
        accepted=True,
        readings=(
            ReadingView("voltage", "V", volts, bench_fake.READ_AT),
            ReadingView("current", "A", 1e-9, bench_fake.READ_AT),
        ),
    )
    return bench_fake.view(roles=(gate, bench_fake.role("drain", "smu1:b")))


def raw_readings(screen: ExperimentsScreen) -> list[str]:
    """What the readings lines say, as drawn (numbers in `<b>`)."""
    return [str(line.property("text")) for line in screen.reading_lines()]


def bold_numbers(screen: ExperimentsScreen) -> list[list[str]]:
    """The text each readings line draws in bold, line by line."""
    return [
        [html.unescape(m) for m in BOLD.findall(text)] for text in raw_readings(screen)
    ]


def regular_text(screen: ExperimentsScreen) -> list[str]:
    """What each line draws outside the bold (the numbers replaced by `#`)."""
    return [html.unescape(BOLD.sub("#", text)) for text in raw_readings(screen)]


def ink(screen: ExperimentsScreen, label: Any) -> int:
    """How much the window paints in `label`'s rectangle (dark on light: the heavier, the more)."""
    window = screen.shown.window
    screen.shown.scroll_into_view(label.item())
    screen.shown.settle()
    item = label.item()  # made after the loop ran, used at once
    box = item.mapRectToScene(QRectF(0, 0, item.width(), item.height())).toAlignedRect()
    image = (
        window.grabWindow().copy(box).convertToFormat(QImage.Format.Format_Grayscale8)
    )
    return sum(
        255 - image.pixelColor(x, y).value()
        for x in range(image.width())
        for y in range(image.height())
    )


def assert_drawn_bold(screen: ExperimentsScreen) -> None:
    """Styled text with numbers in `<b>` only, nothing cut, and the numbers really drawn heavier:
    the same line set as plain text leaves less ink. Last thing a test does (it breaks the binding)."""
    for text, label in zip(raw_readings(screen), screen.reading_lines(), strict=True):
        assert BOLD.findall(text), text
        assert all(NUMBER.fullmatch(html.unescape(n)) for n in BOLD.findall(text))
        assert not label.property("truncated"), text  # no number is cut
        bold = ink(screen, label)
        label.item().setProperty("text", html.unescape(re.sub(r"</?b>", "", text)))
        screen.shown.settle()
        assert bold > ink(screen, label) * 1.03, text


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("language", ["en", "it"])
def test_the_set_and_measured_numbers_are_bold_and_a_change_draws_bold_again(
    experiments_screen: Make, language: str, size: tuple[int, int]
) -> None:
    page = open_run(experiments_screen, "running", bench="accepted", size=size)
    screen = page.screen
    switch(screen, language)
    labels = {"en": ("set", "measured"), "it": ("impostato", "misurato")}[language]
    units = ("pA", "nA")
    assert bold_numbers(screen) == [["0.000", "1.24"], ["0.100", "48.3"]]
    assert regular_text(screen) == [
        f"{labels[0]} # V · {labels[1]} # {unit}" for unit in units
    ]
    screen.show(gate_at(2.5), lambda: any("2.500" in t for t in raw_readings(screen)))
    assert bold_numbers(screen)[0] == ["2.500", "1.00"]
    assert regular_text(screen)[0] == f"{labels[0]} # V · {labels[1]} # nA"
    assert_drawn_bold(screen)


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("language", ["en", "it"])
def test_a_channel_that_only_reads_draws_its_numbers_bold_and_its_names_regular(
    experiments_screen: Make, language: str, size: tuple[int, int]
) -> None:
    screen = experiments_screen(state="lockin-form", real_open=True, size=size)
    open_page(screen, run_fake.LOCKIN)
    switch(screen, language)
    assert ["1.20", "300", "1.20", "14.0"] in bold_numbers(screen)
    phase = {"en": "Phase", "it": "Fase"}[language]
    assert f"X # mV · Y # µV · R # mV · {phase} # deg" in regular_text(screen)
    assert_drawn_bold(screen)
