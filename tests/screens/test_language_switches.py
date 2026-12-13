"""The language switches with more languages (M6.2, G12): the side bar holds two, Settings lists all.

Off-screen, real window; folders only under `tmp_path`."""

from __future__ import annotations

import shutil
from dataclasses import replace
from collections.abc import Callable
from pathlib import Path

import pytest
from nanoapp_core.datafolder import DataFolder
from PySide6.QtCore import QRectF
from tests.conftest import ShownApp
from tests.harness.items import walk
from tests.bridges.test_bridges_language import compile_qm
from tests.screens.test_screens import context, ctrl, keys, open_state, populate

pytest_plugins = ("tests.bridges_support",)

Start = Callable[..., ShownApp]
REAL = Path(__file__).resolve().parent.parent.parent / "src" / "nanoapp" / "i18n"
# By code, as the bridge lists them (English first).
SIX = ["it", "de", "fr", "es", "pt"]
NAMES = ["English", "Deutsch", "Español", "Français", "Italiano", "Português"]
SIZES = [(960, 600), (1120, 700), (1400, 800)]


def i18n(tmp_path: Path, codes: list[str]) -> Path:
    """The real Italian catalogue, and a stub one for every other language in `codes`."""
    folder = tmp_path / "i18n"
    for code in codes:
        if code == "it":
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copy(REAL / "app_it.qm", folder / "app_it.qm")
        else:
            compile_qm(folder, code, code)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def start(
    start_app: Start, tmp_path: Path, codes: list[str], other: str | None = None
) -> ShownApp:
    populate(tmp_path / "data")
    ctx = context(tmp_path, tmp_path / "data", "Alice")
    if other is not None:  # the user's own, kept in their settings
        data = DataFolder(tmp_path / "data")
        alice = data.user("Alice")
        data.save_settings(alice, replace(alice.settings, other_language=other))
    return start_app(context=ctx, i18n=i18n(tmp_path, codes))


def segment_labels(app: ShownApp) -> list:
    """The labels of the side bar's switch, left to right."""
    switch = app.find("languageSwitch")
    codes = {
        entry["code"].upper() for entry in app.bridges.language.snapshot["languages"]
    }
    found = [
        item
        for item in walk(switch, "the language switch")
        if item.property("text") in codes and item.isVisible()
    ]
    return sorted(
        found, key=lambda item: item.mapToScene(item.boundingRect().topLeft()).x()
    )


def draw(app: ShownApp) -> None:
    for _ in range(3):
        app.window.grabWindow()
        app.settle()


def shown_codes(app: ShownApp) -> list[str]:
    labels = segment_labels(app)
    assert all(item.property("truncated") is False for item in labels)
    return [str(item.property("text")) for item in labels]


def check_switch_fits(app: ShownApp) -> None:
    switch = app.find("languageSwitch")
    width, height = float(switch.width()), float(switch.height())
    assert width > 0
    area = QRectF(0, 0, width, height)
    for item in segment_labels(app):
        assert item.property("truncated") is False, item.property("text")
        assert float(item.width()) >= float(item.property("implicitWidth")) - 1
        rect = QRectF(
            item.mapRectToItem(switch, QRectF(0, 0, item.width(), item.height()))
        )
        assert area.adjusted(-1, -1, 1, 1).contains(rect), (rect, area)


@pytest.mark.parametrize(
    ("codes", "expected"),
    [
        ([], ["EN"]),
        (["it"], ["EN", "IT"]),
        (["it", "de"], ["EN", "IT"]),
        (SIX, ["EN", "IT"]),
    ],
)
def test_the_side_bar_shows_at_most_two_readable_segments(
    start_app: Start, tmp_path: Path, codes: list[str], expected: list[str]
) -> None:
    app = start(start_app, tmp_path, codes)
    draw(app)
    assert shown_codes(app) == expected
    check_switch_fits(app)
    assert [
        e["code"].upper() for e in app.bridges.language.snapshot["pair"]
    ] == expected


def test_the_side_bar_holds_the_language_chosen_last(
    start_app: Start, tmp_path: Path
) -> None:
    app = start(start_app, tmp_path, SIX, other="fr")
    draw(app)
    assert shown_codes(app) == ["EN", "FR"]
    app.find("languageSwitch").activated.emit("fr")
    app.wait_until(lambda: app.bridges.language.snapshot["language"] == "fr", "French")
    draw(app)
    assert shown_codes(app) == ["EN", "FR"]
    check_switch_fits(app)


def open_settings(app: ShownApp) -> None:
    ctrl(app, keys()[0].Key_Comma)
    app.wait_until(lambda: open_state(app, "settingsSheet"), "the settings sheet")
    app.settle()


def test_settings_lists_every_language_by_its_own_name(
    start_app: Start, tmp_path: Path
) -> None:
    app = start(start_app, tmp_path, SIX)
    open_settings(app)
    combo = app.find("settingsLanguage")
    assert [e["text"] for e in combo.property("model").toVariant()] == NAMES
    assert app.focus_item().property("currentText") == "English"
    assert app.focus_name() == "settingsLanguage"


def test_a_language_picked_in_settings_by_keyboard_moves_the_side_bar(
    start_app: Start, tmp_path: Path
) -> None:
    app = start(start_app, tmp_path, SIX)
    open_settings(app)
    assert shown_codes(app) == ["EN", "IT"]
    app.key(keys()[0].Key_Down)  # en -> de
    app.wait_until(lambda: app.bridges.language.snapshot["language"] == "de", "German")
    app.settle()
    draw(app)
    assert app.find("settingsLanguage").property("currentValue") == "de"
    assert shown_codes(app) == ["EN", "DE"]
    app.key(keys()[0].Key_Up)  # back to English: the pair keeps German
    app.wait_until(lambda: app.bridges.language.snapshot["language"] == "en", "English")
    app.settle()
    draw(app)
    assert shown_codes(app) == ["EN", "DE"]
    check_switch_fits(app)


def test_the_finder_language_commands_update_the_pair(
    start_app: Start, tmp_path: Path
) -> None:
    app = start(start_app, tmp_path, SIX)
    ctrl(app, keys()[0].Key_F)
    app.wait_until(lambda: open_state(app, "finder"), "the finder")
    app.type("Language: Port")
    app.settle()
    app.key(keys()[0].Key_Return)
    app.wait_until(
        lambda: app.bridges.language.snapshot["language"] == "pt", "Portuguese"
    )
    app.settle()
    draw(app)
    assert shown_codes(app) == ["EN", "PT"]


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("language", ["en", "it"])
def test_both_switches_fit_at_every_width(
    start_app: Start, tmp_path: Path, size: tuple[int, int], language: str
) -> None:
    app = start(start_app, tmp_path, SIX)
    app.window.resize(*size)
    app.wait_until(lambda: app.window.width() == size[0], "the size")
    if language != "en":
        app.find("languageSwitch").activated.emit(language)
        app.wait_until(
            lambda: app.bridges.language.snapshot["language"] == language, language
        )
    draw(app)
    assert shown_codes(app) == ["EN", language.upper() if language != "en" else "IT"]
    check_switch_fits(app)
    window = QRectF(0, 0, size[0], size[1])
    switch = app.find("languageSwitch")
    bar = QRectF(switch.mapRectToScene(QRectF(0, 0, switch.width(), switch.height())))
    assert window.adjusted(-1, -1, 1, 1).contains(bar), (bar, window)
    open_settings(app)
    draw(app)
    combo = app.find("settingsLanguage")
    box = QRectF(combo.mapRectToScene(QRectF(0, 0, combo.width(), combo.height())))
    sheet = app.find("settingsSheet")
    frame = QRectF(*(float(sheet.property(p)) for p in ("x", "y", "width", "height")))
    assert window.adjusted(-1, -1, 1, 1).contains(frame), (frame, window)
    assert box.width() > 0 and box.height() > 0
    texts = [
        item
        for item in walk(combo, "the language combo")
        if item.property("objectName") == "choiceLead"
    ]
    assert texts and all(item.property("truncated") is False for item in texts)


def test_the_settings_combo_is_named_language_for_a_screen_reader(
    start_app: Start, tmp_path: Path
) -> None:
    from PySide6.QtGui import QAccessible

    app = start(start_app, tmp_path, SIX)
    open_settings(app)
    box = app.focus_item()
    assert box.property("currentText") == "English"
    QAccessible.setActive(True)
    interface = QAccessible.queryAccessibleInterface(box)
    assert interface.text(QAccessible.Text.Name) == "Language"
    assert app.find("settingsLanguage").property("accessibleName") == "Language"
