"""The Lucide icons and the image provider that draws them (M4 spec, F1, answer Q4)."""

import logging
import re
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
ICON_DIR = ROOT / "src" / "nanoapp" / "icons"
QML_DIR = ROOT / "src" / "nanoapp" / "qml"

NAMES = """arrow-left arrow-right arrow-down settings plus search x check chevron-right chevron-down chevron-up folder folder-open
folder-plus pencil trash-2 user user-plus users languages sun moon monitor info triangle-alert circle-alert
circle-check external-link flask-conical list cable circle-question-mark window-minimize window-maximize
window-restore window-close chart-line""".split()

QML_FILES = sorted(QML_DIR.rglob("*.qml"))
# `iconName: "a"`, `iconName: cond ? "a" : "b"` (one line), and `name: "a"` inside an `Icon { }`.
VALUE = r"([^\n;]*(?:\n\s*[?:][^\n;]*)*)"  # a binding value, with `?` and `:` lines that continue it
ICON_NAME_BINDING = re.compile(r"\biconName\s*:" + VALUE)
ICON_BLOCK = re.compile(r"\bIcon\s*\{")
NAME_BINDING = re.compile(r"(?m)^\s*name\s*:" + VALUE)
COMPARED = re.compile(r'[!=]==?\s*"[^"\\]*"')  # `tone === "success"` is not a name
STRING = re.compile(r'"([^"\\]*)"')


def _blocks(text: str, opener: re.Pattern[str]) -> list[str]:
    found = []
    for match in opener.finditer(text):
        depth, i = 1, match.end()
        while i < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        found.append(text[match.end() : i])
    return found


def used_icon_names(text: str) -> list[str]:
    values = [m[1] for m in ICON_NAME_BINDING.finditer(text)]
    for block in _blocks(text, ICON_BLOCK):
        values += [m[1] for m in NAME_BINDING.finditer(block)]
    return [s for value in values for s in STRING.findall(COMPARED.sub("", value))]


@pytest.mark.parametrize("name", NAMES)
def test_every_listed_icon_is_an_svg_that_takes_the_colour(name: str) -> None:
    text = (ICON_DIR / f"{name}.svg").read_text(encoding="utf-8")
    assert text.lstrip().startswith("<svg")
    assert "currentColor" in text


def test_the_licence_and_the_readme_are_there() -> None:
    assert "ISC License" in (ICON_DIR / "LICENSE").read_text(encoding="utf-8")
    readme = (ICON_DIR / "README.md").read_text(encoding="utf-8")
    assert "github.com/lucide-icons/lucide" in readme
    assert "ISC" in readme
    assert re.search(r"tag \d+\.\d+\.\d+", readme)


def test_icon_names_lists_the_files() -> None:
    from nanoapp.icons import ICON_DIR as provider_dir
    from nanoapp.icons import icon_names

    assert provider_dir == ICON_DIR
    assert icon_names() == sorted(NAMES)


@pytest.mark.parametrize(
    "path", QML_FILES, ids=lambda p: p.relative_to(QML_DIR).as_posix()
)
def test_every_icon_name_in_the_qml_is_a_file(path: Path) -> None:
    for name in used_icon_names(path.read_text(encoding="utf-8")):
        assert (ICON_DIR / f"{name}.svg").is_file(), f"{path.name}: no icon {name!r}"


def test_the_name_finder_reads_icons_and_icon_name_properties() -> None:
    text = (
        'Icon { size: 4\n name: "a-b" }\n'
        'Foo { iconName: ok ? "c" : "d" }\n'
        'Bar { name: "not-an-icon" }\n'
    )
    assert used_icon_names(text) == ["c", "d", "a-b"]


def render(name: str, colour: str, size: int = 24, provider: Any = None) -> Any:
    from PySide6.QtCore import QSize

    from nanoapp.icons import IconProvider

    provider = provider or IconProvider()
    return provider.requestImage(
        f"{name}?color={colour.replace('#', '%23')}&size={size}", QSize(), QSize()
    )


def test_the_provider_draws_the_icon_in_the_colour_asked(qapp: Any) -> None:
    image = render("check", "#2563eb")
    assert image.width() == image.height() == 24
    wanted = (0x25, 0x63, 0xEB)
    seen = 0
    for x in range(24):
        for y in range(24):
            pixel = image.pixelColor(x, y)
            if pixel.alpha() == 0:
                continue
            seen += 1
            # Soft edges lose precision in the premultiplied image; the solid middle must be exact.
            tolerance = 4 if pixel.alpha() >= 128 else 24
            for got, want in zip(pixel.getRgb()[:3], wanted):
                assert abs(got - want) <= tolerance, (x, y, pixel.getRgb())
    assert seen, "nothing was drawn"
    assert any(
        image.pixelColor(x, y).alpha() == 255 for x in range(24) for y in range(24)
    )


def test_the_provider_follows_the_size_asked(qapp: Any) -> None:
    assert render("x", "#ffffff", 40).width() == 40


def test_an_unknown_name_gives_a_transparent_image_and_one_warning(
    qapp: Any, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING, logger="nanoapp.app"):
        from nanoapp.icons import IconProvider

        provider = IconProvider()
        first = render("no-such-icon", "#ffffff", 16, provider)
        second = render("no-such-icon", "#ffffff", 16, provider)
        render("../settings", "#ffffff", 16, provider)
    assert first.width() == second.width() == 16
    assert all(
        first.pixelColor(x, y).alpha() == 0 for x in range(16) for y in range(16)
    )
    warnings = [r for r in caplog.records if r.name == "nanoapp.app"]
    assert [r.getMessage().count("no-such-icon") for r in warnings[:1]] == [1]
    assert len(warnings) == 2  # once for the name, once for the other name


def test_the_icon_component_loads_the_picture_through_the_provider(
    qapp: Any, qml_engine: Any, load_qml: Any, process_events: Any
) -> None:
    from nanoapp.icons import IconProvider

    qml_engine.addImageProvider("icons", IconProvider())
    icon = load_qml(
        'import QtQuick\nimport NanoApp.Controls\nIcon { name: "check"; color: "#ff0000" }\n'
    )
    process_events()
    assert "image://icons/check" in icon.property("source").toString()


def test_the_provider_keeps_the_alpha_of_the_colour(qapp: Any) -> None:
    image = render("check", "#80ff0000", 24)
    alphas = [image.pixelColor(x, y).alpha() for x in range(24) for y in range(24)]
    assert 120 <= max(alphas) <= 136
    solid = [
        image.pixelColor(x, y)
        for x in range(24)
        for y in range(24)
        if image.pixelColor(x, y).alpha() >= 120
    ]
    assert solid
    for pixel in solid:
        assert pixel.red() > 240 and pixel.green() < 16 and pixel.blue() < 16


HIGH_DPI = """
import sys
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from nanoapp.app import QML_DIR
from nanoapp.icons import IconProvider

app = QGuiApplication(["x"])
engine = QQmlEngine()
engine.addImportPath(str(QML_DIR))
engine.addImageProvider("icons", IconProvider())
component = QQmlComponent(engine)
component.setData(
    b"import QtQuick\\nimport QtQuick.Layouts\\nimport NanoApp.Controls\\n"
    b"RowLayout { Icon { name: 'check'; size: 20 } }",
    QUrl("x.qml"),
)
row = component.create()
app.processEvents()
icon = row.childItems()[0]
print(
    icon.property("source").toString(),
    icon.property("width"),
    icon.property("height"),
    file=sys.stdout,
)
"""


def test_a_pixel_ratio_of_two_asks_for_twice_the_pixels_and_keeps_the_size(
    tmp_path: Path,
) -> None:
    import os
    import subprocess
    import sys

    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_SCALE_FACTOR": "2"}
    done = subprocess.run(
        [sys.executable, "-c", HIGH_DPI],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    source, width, height = done.stdout.split()
    assert source.endswith("&size=40"), source
    # In a layout too, the icon keeps its logical size, not the picture's pixels.
    assert (float(width), float(height)) == (20, 20)
