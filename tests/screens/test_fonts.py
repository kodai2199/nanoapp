"""The Inter typeface the app ships (M4.1, step 1)."""

import logging
import shutil
import tempfile
from pathlib import Path

import pytest

from nanoapp import fonts
from tests.harness.items import walk

SHIPPED_DIR = fonts.FONT_DIR  # `folder` below replaces `fonts.FONT_DIR`

pytest_plugins = ("tests.bridges_support",)

SHIPPED = [
    "Inter-Regular.ttf",
    "Inter-Medium.ttf",
    "Inter-SemiBold.ttf",
    "Inter-Bold.ttf",
]


def test_all_four_weights_are_available(qapp) -> None:
    from PySide6.QtGui import QFontDatabase

    assert fonts.load() == "Inter"
    have = {
        QFontDatabase.weight("Inter", style) for style in QFontDatabase.styles("Inter")
    }
    assert {400, 500, 600, 700} <= have


DIGITS = """
import QtQuick
import NanoApp.Theme
Row {
    property alias plain1: plain1.width
    property alias plain0: plain0.width
    property alias tab1: tab1.width
    property alias tab0: tab0.width
    Text { id: plain1; text: "1111"; font.family: "Inter"; font.pixelSize: 40 }
    Text { id: plain0; text: "0000"; font.family: "Inter"; font.pixelSize: 40 }
    Text { id: tab1; text: "1111"; font.family: "Inter"; font.pixelSize: 40
           font.features: Theme.tabularDigits }
    Text { id: tab0; text: "0000"; font.family: "Inter"; font.pixelSize: 40
           font.features: Theme.tabularDigits }
}
"""


def test_tabular_digits_make_equal_widths(qapp, load_qml, process_events) -> None:
    assert fonts.load() == "Inter"
    row = load_qml(DIGITS)
    process_events()
    assert row.property("tab1") == row.property("tab0") > 0


@pytest.fixture
def folder(monkeypatch: pytest.MonkeyPatch) -> Path:
    # Not `tmp_path`, which goes with the test: Qt reads a loaded font's file for as long as
    # the process lives, and later screens would be drawn without it.
    folder = Path(tempfile.mkdtemp())
    # Without Inter, but with the brand font, so the one warning counted is Inter's.
    shutil.copy(SHIPPED_DIR / fonts.BRAND_FILE, folder / fonts.BRAND_FILE)
    monkeypatch.setattr(fonts, "FONT_DIR", folder)
    return folder


def _warnings(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [
        r
        for r in caplog.records
        if r.name == "nanoapp.app" and r.levelno == logging.WARNING
    ]


def test_an_empty_folder_gives_no_family_and_one_warning(qapp, folder, caplog) -> None:
    assert fonts.load() == ""
    assert len(_warnings(caplog)) == 1


def test_a_file_that_is_not_a_font_gives_no_family_and_one_warning(
    qapp, folder, caplog
) -> None:
    for name in SHIPPED:
        (folder / name).write_bytes(b"not a font")
    assert fonts.load() == ""
    assert len(_warnings(caplog)) == 1


def test_load_adds_the_brand_font_once(qapp) -> None:
    from PySide6.QtGui import QFontDatabase

    assert fonts.load() == "Inter"
    assert fonts.BRAND_FAMILY == "Space Grotesk"
    assert fonts.BRAND_FAMILY in QFontDatabase.families()
    assert fonts._loaded[fonts.FONT_DIR / fonts.BRAND_FILE] >= 0
    before = dict(fonts._loaded)
    assert fonts.load() == "Inter"
    assert fonts._loaded == before


def _inter_only(folder: Path) -> Path:
    for name in SHIPPED:
        shutil.copy(SHIPPED_DIR / name, folder / name)
    return folder


@pytest.mark.parametrize("broken", ["missing", "not a font"])
def test_a_bad_brand_font_warns_once_and_leaves_the_result_alone(
    qapp, folder, caplog, broken: str
) -> None:
    if broken == "missing":
        (folder / fonts.BRAND_FILE).unlink()
    else:
        (folder / fonts.BRAND_FILE).write_bytes(b"not font")
    _inter_only(folder)
    assert fonts.load() == "Inter"
    (warning,) = _warnings(caplog)
    assert "Space Grotesk" in warning.getMessage()


def test_the_system_family_is_a_name_and_ignores_the_application_font(
    qapp, keep_app_font
) -> None:
    from PySide6.QtGui import QGuiApplication

    before = fonts.system_family()
    assert before
    font = QGuiApplication.font()
    font.setFamily("Inter")
    QGuiApplication.setFont(font)
    assert fonts.system_family() == before


def _text_families(shown) -> set[str]:
    """Font families of the visible texts of a running window, but the wordmark's, which keeps the logo's face."""
    brand = shown.find("brandWord")
    families = set()
    for item in walk(shown.window.contentItem(), "the texts of the window"):
        if (
            item.isVisible()
            and item.property("text")
            and item.property("font") is not None
            and not (brand and brand.isAncestorOf(item))
        ):
            families.add(item.property("font").family())
    return families


def test_the_app_starts_in_inter_and_follows_the_setting(
    start_app, keep_app_font
) -> None:
    from PySide6.QtGui import QGuiApplication

    shown = start_app()
    assert QGuiApplication.font().family() == "Inter"
    assert _text_families(shown) == {"Inter"}
    assert shown.bridges.shell.setFont("system")
    shown.settle()
    assert QGuiApplication.font().family() == fonts.system_family()
    assert _text_families(shown) == {fonts.system_family()}


TEXT_CLASSES = ("QQuickText", "QQuickTextInput", "QQuickTextEdit")


@pytest.mark.parametrize(
    ("popup", "chord"),
    [
        ("", None),
        ("finder", "F"),
        ("newProjectDialog", "N"),
        ("settingsSheet", "Comma"),
    ],
)
def test_changing_the_family_reaches_every_text_of_the_window_and_its_popups(
    start_app, keep_app_font, tmp_path, popup: str, chord: str | None
) -> None:
    from PySide6.QtCore import Qt
    from nanoapp_core.datafolder import DataFolder

    data = tmp_path / "data"
    DataFolder(data).create_user("Alice")
    (data / "Alice" / "Curves").mkdir()
    shown = start_app()
    shown.wait_images()
    if chord:
        shown.key(getattr(Qt.Key, f"Key_{chord}"), Qt.KeyboardModifier.ControlModifier)
        shown.wait_until(lambda: shown.opened(popup), f"{popup} did not open")
    shown.settle()
    assert shown.bridges.shell.setFont("system")
    shown.settle()
    # The popups hang under the window's overlay, a child of its content item.
    texts = [
        item
        for item in walk(shown.window.contentItem(), "the texts of the window")
        if any(item.inherits(name) for name in TEXT_CLASSES)
        and item.isVisible()
        and item.property("text")
    ]
    if popup:
        content = shown.find(popup).property("contentItem")
        assert shown.window.contentItem().isAncestorOf(content), popup
    assert len(texts) >= 20
    family = fonts.system_family()
    # the wordmark keeps the logo's own face (Space Grotesk) whatever the family
    brand = shown.find("brandWord")
    wrong = [
        (item.property("text")[:20], item.property("font").family())
        for item in texts
        if item.property("font").family() != family
        and not (brand and brand.isAncestorOf(item))
    ]
    assert wrong == []


def test_the_shell_asks_the_system_family_even_for_inter(
    qapp, make_set, folders, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[int] = []
    real = fonts.system_family
    monkeypatch.setattr(fonts, "system_family", lambda: asked.append(1) or real())
    shell = make_set().shell
    assert shell.font == "inter" and shell.fontFamily == "Inter"
    assert asked  # before any setFont of the app
    assert shell.fontFamily != real()
