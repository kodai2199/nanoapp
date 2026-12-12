"""The Inter typeface the app ships (M4.1, step 1)."""

import logging
import shutil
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


@pytest.mark.parametrize("name", [*SHIPPED, "LICENSE.txt", "README.md"])
def test_the_files_and_the_licence_ship(name: str) -> None:
    assert (fonts.FONT_DIR / name).is_file()


def test_the_readme_names_the_release_and_the_licence_is_the_ofl() -> None:
    readme = (fonts.FONT_DIR / "README.md").read_text(encoding="utf-8")
    assert "rsms/inter" in readme and "4.1" in readme
    assert (
        "SIL OPEN FONT LICENSE"
        in (fonts.FONT_DIR / "LICENSE.txt").read_text(encoding="utf-8").upper()
    )


def test_load_returns_inter_and_is_safe_twice(qapp) -> None:
    assert fonts.load() == "Inter"
    assert fonts.load() == "Inter"


def test_the_weights_are_different_faces(qapp) -> None:
    from PySide6.QtGui import QFont, QFontMetrics

    assert fonts.load() == "Inter"
    widths = {}
    for weight in (QFont.Weight.Normal, QFont.Weight.Bold):
        font = QFont("Inter", 20)
        font.setWeight(weight)
        assert font.family() == "Inter"
        widths[weight] = QFontMetrics(font).horizontalAdvance("Hamburgefonstiv 0123")
    assert widths[QFont.Weight.Normal] != widths[QFont.Weight.Bold]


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
def folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    # Without Inter, but with the brand font, so the one warning counted is Inter's.
    shutil.copy(SHIPPED_DIR / fonts.BRAND_FILE, tmp_path / fonts.BRAND_FILE)
    monkeypatch.setattr(fonts, "FONT_DIR", tmp_path)
    return tmp_path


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


def test_the_brand_font_ships_with_its_licence_and_a_readme_paragraph() -> None:
    assert (fonts.FONT_DIR / fonts.BRAND_FILE).is_file()
    licence = (fonts.FONT_DIR / "SpaceGrotesk-OFL.txt").read_text(encoding="utf-8")
    assert "SIL OPEN FONT LICENSE" in licence.upper()
    assert "Space Grotesk" in (fonts.FONT_DIR / "README.md").read_text(encoding="utf-8")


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


def test_a_missing_brand_font_warns_once_and_leaves_the_result_alone(
    qapp, folder, caplog
) -> None:
    (folder / fonts.BRAND_FILE).unlink()
    _inter_only(folder)
    assert fonts.load() == "Inter"
    (warning,) = _warnings(caplog)
    assert "Space Grotesk" in warning.getMessage()
    assert "Inter not loaded" not in warning.getMessage()


def test_a_brand_file_that_is_not_a_font_warns_once_and_leaves_the_result_alone(
    qapp, folder, caplog
) -> None:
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
    """Font families of the visible texts of a running window."""
    families = set()
    for item in walk(shown.window.contentItem(), "the texts of the window"):
        if (
            item.isVisible()
            and item.property("text")
            and item.property("font") is not None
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
    wrong = [
        (item.property("text")[:20], item.property("font").family())
        for item in texts
        if item.property("font").family() != family
    ]
    assert wrong == []


def test_the_system_family_is_kept_from_the_first_ask(
    qapp, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The fixture has forced Inter on the application; the system's own family is still asked.
    monkeypatch.setattr(fonts, "_system", None)
    first = fonts.system_family()
    assert first and first != "Inter"
    assert fonts._system == first
    monkeypatch.setattr(fonts, "_system", "kept")
    assert fonts.system_family() == "kept"  # read once, not again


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
