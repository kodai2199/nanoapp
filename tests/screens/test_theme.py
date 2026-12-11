"""The design tokens of `NanoApp.Theme` (M4 spec, F1 and F2).

The colour tables are read as text from Theme.qml, so the contrast rules are
checked in both schemes without a window; a few tests load the singleton
off-screen to see the scheme switch.
"""

import re
from pathlib import Path

import pytest

THEME = Path(__file__).resolve().parent.parent.parent / "src/nanoapp/qml/NanoApp/Theme"
SOURCE = (THEME / "Theme.qml").read_text(encoding="utf-8")

COLOUR_LINE = re.compile(
    r'^\s*readonly property color (\w+): dark \? "(#[0-9a-fA-F]{6}|#[0-9a-fA-F]{8})"'
    r' : "(#[0-9a-fA-F]{6}|#[0-9a-fA-F]{8})"\s*$',
    re.MULTILINE,
)
COLOURS = {
    m[1]: {"dark": m[2].lower(), "light": m[3].lower()}
    for m in COLOUR_LINE.finditer(SOURCE)
}

FRAME_SURFACES = ["surfaceSide", "surfaceCanvas", "surfaceCard", "surfaceOverlay"]
ROLES = [
    "surface", "surfaceSunken", "surfaceHover", "surfacePressed", "surfaceSelected",
    "text", "textMuted", "textDisabled",
    "accent", "accentHover", "accentPressed", "accentContrast", "accentText",
    "divider", "outline", "focus",
    "success", "successSurface", "warning", "warningSurface", "warningLine", "danger", "dangerSurface",
    "scrim", "clear",
    "surfaceSide", "surfaceCanvas", "surfaceCard", "surfaceOverlay", "dividerStrong",
    "textSecondary", "textFaint", "accentSoft", "accentRing", "keyFill", "keyLine",
    "badgeFill", "markStroke", "dangerFill", "dangerFillText", "segmentThumb", "shadowColor",
]  # fmt: skip

TOKENS = {
    "space1": 4, "space2": 8, "space3": 12, "space4": 16, "space5": 24, "space6": 32, "space7": 48,
    "radiusSmall": 6, "radiusFull": 999,
    "borderWidth": 1, "focusWidth": 2,
    "textDisplay": 28,
    "weightRegular": 400, "weightMedium": 500, "weightBold": 600,
    "controlHeightSmall": 28, "rowHeight": 52, "iconSmall": 16, "icon": 20,
    "durationFast": 100, "durationNormal": 180,
    "textCaps": 11, "textDetail": 12, "textBody": 13, "textName": 14, "textNumber": 18,
    "textTitle": 28, "textCardTitle": 16, "controlHeightLarge": 40, "findFieldWidth": 320,
    "radiusMedium": 10, "radiusLarge": 14,
    "controlHeight": 34, "navRowHeight": 52, "navRowHeightSmall": 34,
    "sidebarWidth": 232, "contentPadding": 28, "gridGap": 16, "cardMinWidth": 280,
    "gridMaxColumns": 4, "contentMaxWidth": 1280, "windowMinWidth": 960, "windowMinHeight": 600, "settingChoiceWidth": 216,
    "shadowOffset": 12, "shadowSpread": 32,
    "iconTiny": 14, "iconMedium": 18, "markSize": 24, "avatarSize": 32, "avatarSizeSmall": 20,
    "keyHeight": 20, "keyHeightSmall": 18, "tagHeight": 20, "statusLineHeight": 32,
    "segmentedHeight": 32, "cardHeight": 120, "menuWidth": 264, "menuItemHeight": 32,
    "finderWidth": 560, "selectionRingWidth": 3, "dotSize": 3, "letterSpacingCaps": 0.6,
    "textReading": 22, "instrumentCardHeight": 148, "channelCardMinWidth": 400, "chipMinWidth": 24, "stateDotSize": 8, "stateDotHalo": 3, "compactFieldWidth": 112, "unitMaxShare": 0.3,
}  # fmt: skip

SCHEMES = ["light", "dark"]
SURFACES = ["surface", "surfaceCard"]
AT_LEAST_4_5 = (
    [(fg, bg) for fg in ("text", "textMuted", "accentText", "success", "warning", "danger") for bg in SURFACES]
    + [("text", bg) for bg in ("surfaceSunken", "surfaceHover", "surfacePressed", "surfaceSelected")]
    + [("accentText", "surfaceSelected")]
    + [("accentContrast", bg) for bg in ("accent", "accentHover", "accentPressed")]
    + [("success", "successSurface"), ("warning", "warningSurface"), ("danger", "dangerSurface")]
    + [(fg, bg) for fg in ("text", "textMuted") for bg in FRAME_SURFACES]
    + [("accentText", "accentSoft"), ("textSecondary", "surfaceSide")]
    + [("textSecondary", "badgeFill"), ("accentContrast", "accent")]
    + [("dangerFillText", "dangerFill")]
    + [(fg, "surfaceCard") for fg in ("danger", "success", "accentText")]
    + [("danger", "surfaceOverlay"), ("text", "segmentThumb"), ("textMuted", "surfaceSunken")]
    # The bench: tags and buttons in the two new tones, state text on a card and on a selected one.
    + [("warning", "surfaceCard"), ("warning", "surfaceOverlay"), ("success", "surfaceOverlay")]
    + [("textSecondary", "surfaceCard"), ("textSecondary", "accentSoft"), ("danger", "accentSoft")]
    + [("warning", "accentSoft"), ("success", "accentSoft")]
)  # fmt: skip
AT_LEAST_3 = (
    [("dangerFill", "surfaceCard"), ("markStroke", "accent")]
    + [(fg, bg) for fg in ("outline", "focus", "accent") for bg in SURFACES]
    + [("textFaint", bg) for bg in FRAME_SURFACES]
)
WARNING_OUTLINE_ON = ["surfaceCard", "surfaceOverlay", "accentSoft"]
# `dividerStrong` is left out on purpose: it draws card hovers, menu edges and dashed outlines,
# never the edge that makes a control findable (fields and buttons keep `outline`, at least 3:1).


def luminance(colour: str) -> float:
    """WCAG relative luminance of `#rrggbb`."""
    channels = []
    for i in (1, 3, 5):
        c = int(colour[i : i + 2], 16) / 255
        channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_the_qmldir_declares_the_singleton() -> None:
    lines = (THEME / "qmldir").read_text(encoding="utf-8").splitlines()
    assert "module NanoApp.Theme" in lines
    assert "singleton Theme 1.0 Theme.qml" in lines
    assert "pragma Singleton" in SOURCE


@pytest.mark.parametrize("role", ROLES)
def test_every_colour_role_is_one_line_of_the_given_shape(role: str) -> None:
    assert role in COLOURS, f"{role} is missing or not in the shape `dark ? ... : ...`"


def test_no_colour_line_is_extra() -> None:
    assert sorted(COLOURS) == sorted(ROLES)


def test_the_alpha_form_is_for_the_scrim_the_shadow_and_clear_only() -> None:
    for role, values in COLOURS.items():
        for value in values.values():
            assert (len(value) == 9) == (role in ("scrim", "clear", "shadowColor")), (
                role
            )


def test_the_accent_is_fixed() -> None:
    assert COLOURS["accent"] == {"dark": "#5b8cff", "light": "#2563eb"}


@pytest.mark.parametrize(("name", "value"), TOKENS.items())
def test_every_other_token_has_its_value(name: str, value: int) -> None:
    pattern = rf"^\s*readonly property (?:int|real) {name}: {value}\s*$"
    assert re.search(pattern, SOURCE, re.MULTILINE), name


def test_the_font_family_is_set_from_outside_and_defaults_to_the_application_font() -> (
    None
):
    assert re.search(
        r"^\s*property string fontFamily: Application\.font\.family",
        SOURCE,
        re.MULTILINE,
    )


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize(("fg", "bg"), AT_LEAST_4_5)
def test_text_contrast_is_at_least_4_5(scheme: str, fg: str, bg: str) -> None:
    fore = fg if fg.startswith("#") else COLOURS[fg][scheme]
    ratio = contrast(fore, COLOURS[bg][scheme])
    assert ratio >= 4.5, f"{scheme}: {fg} on {bg} is {ratio:.2f}"


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize(("fg", "bg"), AT_LEAST_3)
def test_non_text_contrast_is_at_least_3(scheme: str, fg: str, bg: str) -> None:
    ratio = contrast(COLOURS[fg][scheme], COLOURS[bg][scheme])
    assert ratio >= 3.0, f"{scheme}: {fg} on {bg} is {ratio:.2f}"


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("bg", WARNING_OUTLINE_ON)
def test_the_warning_outline_is_a_non_text_boundary_of_at_least_3_to_1_on_its_surfaces(
    scheme: str, bg: str
) -> None:
    """`warningLine` draws the edge of a warning tag, field and button: a non-text outline needs 3:1."""
    ratio = contrast(COLOURS["warningLine"][scheme], COLOURS[bg][scheme])
    assert ratio >= 3.0, f"{scheme}: warningLine on {bg} is {ratio:.2f}"


PROBE = """
import QtQuick
import NanoApp.Theme

QtObject {
    property string want: "system"
    property Binding link: Binding { target: Theme; property: "scheme"; value: want }
    readonly property bool dark: Theme.dark
%s}
"""
ROLE_PROBE = PROBE % "".join(
    f"    readonly property color r_{role}: Theme.{role}\n" for role in ROLES
)
SIMPLE_PROBE = PROBE % "    readonly property color surface: Theme.surface\n"


def argb(value: str) -> str:
    """`#aarrggbb` of a parsed colour, so it can be compared with QColor.name(HexArgb)."""
    return value if len(value) == 9 else "#ff" + value[1:]


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_loaded_singleton_has_every_role_as_written(load_qml, scheme: str) -> None:
    from PySide6.QtGui import QColor

    probe = load_qml(ROLE_PROBE, want=scheme)
    for role in ROLES:
        got = probe.property(f"r_{role}").name(QColor.NameFormat.HexArgb)
        assert got == argb(COLOURS[role][scheme]), f"{scheme}: {role}"
    assert probe.property("dark") is (scheme == "dark")


def test_no_property_is_named_like_a_change_handler() -> None:
    """QML reads `Theme.onAccent` as the change handler of `accent`, not as a colour."""
    names = re.findall(r"^\s*(?:readonly )?property \w+ (\w+):", SOURCE, re.MULTILINE)
    assert names
    assert [n for n in names if re.match(r"on[A-Z]", n)] == []


def test_the_scheme_can_change_after_loading(load_qml, process_events) -> None:
    probe = load_qml(SIMPLE_PROBE, want="light")
    probe.setProperty("want", "dark")
    process_events()
    assert probe.property("surface").name() == COLOURS["surface"]["dark"]


# The real file with the system's colour scheme replaced by a settable property: the one way to
# watch `dark` follow the system on a platform that ignores setColorScheme (offscreen does).
SYSTEM = "Application.styleHints.colorScheme"


def fake_system_theme() -> str:
    fake = SOURCE.replace("pragma Singleton\n", "", 1)
    fake = fake.replace(SYSTEM, "sysScheme")
    fake = fake.replace(
        "    property string scheme:",
        "    property int sysScheme: Qt.ColorScheme.Light\n    property string scheme:",
        1,
    )
    assert "sysScheme" in fake and SYSTEM not in fake
    return fake


def test_dark_follows_the_system_live_in_a_test_double(
    load_qml, process_events
) -> None:
    theme = load_qml(fake_system_theme())
    dark, light = 2, 1  # Qt.ColorScheme.Dark and Light
    assert theme.property("scheme") == "system"
    assert theme.property("dark") is False
    theme.setProperty("sysScheme", dark)
    process_events()
    assert theme.property("dark") is True
    assert theme.property("surface").name() == COLOURS["surface"]["dark"]
    theme.setProperty("sysScheme", light)
    process_events()
    assert theme.property("dark") is False
    assert theme.property("surface").name() == COLOURS["surface"]["light"]


@pytest.mark.parametrize(
    ("scheme", "when_system_dark", "when_system_light"),
    [
        ("light", False, False),
        ("dark", True, True),
        ("system", True, False),
        ("Dark", True, False),  # an unknown name behaves as "system"
        ("", True, False),
    ],
)
def test_an_explicit_scheme_ignores_the_system(
    load_qml,
    process_events,
    scheme: str,
    when_system_dark: bool,
    when_system_light: bool,
) -> None:
    theme = load_qml(fake_system_theme(), scheme=scheme, sysScheme=2)
    assert theme.property("dark") is when_system_dark
    theme.setProperty("sysScheme", 1)
    process_events()
    assert theme.property("dark") is when_system_light


def test_the_system_scheme_is_read_from_the_application_style_hints() -> None:
    assert "Application.styleHints.colorScheme" in SOURCE
    assert "Qt.ColorScheme.Dark" in SOURCE


def test_the_system_scheme_follows_the_application_live(
    load_qml, process_events
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication

    hints = QGuiApplication.styleHints()
    if not hasattr(hints, "setColorScheme"):
        pytest.skip("this Qt cannot set the colour scheme")
    try:
        hints.setColorScheme(Qt.ColorScheme.Dark)
        if hints.colorScheme() != Qt.ColorScheme.Dark:
            pytest.skip(
                "this Qt platform ignores setColorScheme (the offscreen one does)"
            )
        probe = load_qml(SIMPLE_PROBE, want="system")
        process_events()
        assert probe.property("dark") is True
        assert probe.property("surface").name() == COLOURS["surface"]["dark"]
        hints.setColorScheme(Qt.ColorScheme.Light)
        process_events()
        assert probe.property("dark") is False
        assert probe.property("surface").name() == COLOURS["surface"]["light"]
    finally:
        hints.unsetColorScheme()


@pytest.mark.parametrize("scheme", SCHEMES)
def test_clear_is_fully_transparent(scheme: str) -> None:
    assert COLOURS["clear"][scheme] == "#00000000"


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_shadow_has_alpha_and_the_selection_ring_has_none(scheme: str) -> None:
    assert len(COLOURS["shadowColor"][scheme]) == 9
    assert len(COLOURS["accentRing"][scheme]) == 7


def test_the_tabular_digits_token_is_the_tnum_feature() -> None:
    assert re.search(r"readonly property var tabularDigits: \(\{ tnum: 1 \}\)", SOURCE)


FONT_PROBE = """
import QtQuick
import NanoApp.Theme
QtObject {
    property string want: ""
    property Binding link: Binding {
        target: Theme; property: "fontFamily"; value: want; when: want !== ""
    }
    readonly property string family: Theme.fontFamily
}
"""


def test_the_font_family_is_bound_from_outside_and_empty_keeps_the_application_font(
    load_qml, process_events
) -> None:
    from PySide6.QtGui import QGuiApplication

    probe = load_qml(FONT_PROBE)
    process_events()
    assert probe.property("family") == QGuiApplication.font().family()
    probe.setProperty("want", "Some Family")
    process_events()
    assert probe.property("family") == "Some Family"
    probe.setProperty("want", "")
    process_events()
    assert probe.property("family") == QGuiApplication.font().family()
