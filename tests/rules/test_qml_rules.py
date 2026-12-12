"""Tests of the QML checks (M4 spec, "How the look is kept honest").

The first half tests each check on small sources; the second half runs them on the real QML files.
"""

import importlib.util
import sys
from pathlib import Path

import pytest

# `--import-mode=importlib` does not put this folder on sys.path, so the helper is loaded by path.
_spec = importlib.util.spec_from_file_location(
    "qml_rules", Path(__file__).resolve().parent.parent / "qml_rules.py"
)
assert _spec is not None and _spec.loader is not None
rules = importlib.util.module_from_spec(_spec)
sys.modules["qml_rules"] = rules
_spec.loader.exec_module(rules)


# --- strip_comments ---


def test_strip_comments_keeps_lines_and_strings():
    source = 'a: 1 // gone\n/* two\nlines */ b: "http://x" // c\n'
    out = rules.strip_comments(source)
    assert out.count("\n") == source.count("\n")
    assert "gone" not in out and "two" not in out and "// c" not in out
    assert 'b: "http://x"' in out
    assert out.splitlines()[2].startswith("        ")


def test_strip_comments_handles_quotes_and_escapes():
    out = rules.strip_comments(r"""t: "say \"//hi\"" // real
u: '//x'""")
    assert r'"say \"//hi\""' in out
    assert "real" not in out
    assert "'//x'" in out


# --- colour_violations ---


@pytest.mark.parametrize(
    "source",
    [
        'color: "#fff"',
        'color: "#ffff"',
        'color: "#2563eb"',
        'border.color: "#802563eb"',
        'text: "red"',  # a colour name is a colour wherever it stands
        'objectName: "white"',
        'if (a.color == "red") {}',
        'ListElement { swatch: "red" }',
        'property var accent: "red"',
        'property string accent: "red" // lint-ok: not a colour',  # no waiver for colours
        'Item { color: "red" } // lint-ok: reason given here',
        'console.log("navy")',
        'color: Color.mix("blue", "red", .5)',
        'Qt.alpha("red", .5)',
        'text: qsTr("<font color=\\"#cc0000\\">Error</font>")',
        "text: qsTr(\"<span style='color:red'>x</span>\")",
        'text: "<font color=red>Error</font>"',
        'text: "<font color=\\"#abc\\">x</font>"',
        "text: \"<p style='background-color: navy'>x</p>\"",
        'text: qsTr("Total #abcdef")',
        'text: "#12345678"',
        "color: Qt.rgba(0, 0, 0, 1)",
        "color: Qt.hsla(0.5, 1, 1, 1)",
        "color: Qt.hsva(0.5, 1, 1, 1)",
        'color: Qt.color("x")',
        'color: "red"',
        'color: "White"',
        'borderColor: "darkgrey"',
        'color: dark ? "black" : Theme.text',
        'Rectangle { color: "navy" }',
        'item.color = "teal"',
        # the reviewer's false negatives
        'Rectangle {\n  color: ok\n    ? "red"\n    : "blue"\n}',
        'Rectangle {\n  color:\n    "red"\n}',
        'Rectangle {\n  onX: { r.color = ok\n    ? "red" : "blue" }\n}',
        'Rectangle { onX: { r.color = "red" } }',
        'function f() { r.color = "red" }',
        'Material.accent: "red"',
        'Material.background: "navy"',
        'Universal.accent: "teal"',
        'palette.window: "white"',
        'property color accent: "red"',
        'readonly property color accent: dark ? "red" : "blue"',
        'Canvas { onPaint: { ctx.fillStyle = "red" } }',
        'Canvas { onPaint: { ctx.strokeStyle = "red" } }',
        'color: "#" + "ff0000"',
        'color: "#ff" + hex',
        'color: Qt.lighter("red")',
        'color: Qt.darker("navy", 1.2)',
        'color: Qt.tint(base, "#80ff0000")',
        'color: Qt.alpha("red", 0.5)',
        'x: foo().color = "red"',
    ],
)
def test_colour_violations_caught(source):
    assert rules.colour_violations(source), source


@pytest.mark.parametrize(
    "source",
    [
        'color: "transparent"',
        "color: Theme.accent",
        "color: Theme.rgba(1)",
        'color: "#12"',
        'color: "#12345"',
        "color: parent.color",
        'if (a.color === "x") {}',
        '// color: "#fff"',
        "/* color: Qt.rgba(1,1,1,1) */",
        'text: "see // #fff"',  # inside a string, with a // before it
        'text: qsTr("#fff")',
        'text: qsTr("Issue #123")',
        'text: qsTr("#" + "x")',
        'text: "Issue #" + n',  # not a colour: the literal is not made of hex digits
        'color: qsTr("Red")',
        # a hex of 3 or 4 digits is a colour only in a colour context
        'text: "#abc"',
        'text: "#123"',
        'text: "#bad"',
        'Text { text: "#" + (index + 1) }',
        'Text { text: "#12" + n }',
        'text: qsTr("<b>Error</b>")',
        'text: qsTr("Issue #123")',
        'text: "Colour: " + name',
        'text: qsTr("Background")',
    ],
)
def test_colour_violations_fine(source):
    assert rules.colour_violations(source) == [], source


def test_a_waiver_never_covers_a_colour():
    source = 'Item { color: "#2563eb" } // lint-ok: brand colour, for now\n'
    assert rules.colour_violations(source) == [(1, "#2563eb")]
    assert rules.untranslated('text: "transparent"') == [(1, "transparent")]
    assert rules.colour_violations('x: "navy" // lint-ok: not a colour at all') == [
        (1, "navy")
    ]


def test_colour_violations_reports_line_and_text():
    source = 'Item {\n  // color: "#000"\n  color: "#123456"\n  border.color: Qt.rgba(1, 1, 1, 1)\n}\n'
    assert rules.colour_violations(source) == [(3, "#123456"), (4, "Qt.rgba(")]


def test_colour_violations_reports_named_colour_on_its_own_line():
    assert rules.colour_violations(
        'R {\n  color: ok\n    ? "red"\n    : "blue"\n}'
    ) == [
        (3, "red"),
        (4, "blue"),
    ]


# --- untranslated ---


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('text: "Open"', ["Open"]),
        ('text: ok ? "Yes" : qsTr("No")', ["Yes"]),
        ('text: ok ? qsTr("Yes") : "No"', ["No"]),
        ('Accessible.name: "Close"', ["Close"]),
        ('Accessible.description: "Closes it"', ["Closes it"]),
        ('placeholderText: "Search"', ["Search"]),
        ('title: "Users" + suffix', ["Users"]),
        ('ToolTip.text: "Help"', ["Help"]),
        ('Button { text: "Go"; onClicked: x() }', ["Go"]),
        ('Text { id: t; text: "Hi" }', ["Hi"]),
        ('property string label: "Hello"', ["Hello"]),
        ('text: qsTr("A") + "b"', ["b"]),
        ("text: 'Single'", ["Single"]),
        ('text: qsTr("Open %1").arg("items")', ["items"]),
        # the reviewer's false negatives
        ('Text {\n  text: ok\n    ? "Yes"\n    : "No"\n}', ["Yes", "No"]),
        ('Text {\n  text:\n    "Hello"\n}', ["Hello"]),
        ('ComboBox {\n  model: [\n    "Light",\n    "Dark"\n  ]\n}', ["Light", "Dark"]),
        ('Button { onClicked: title = "Done" }', ["Done"]),
        ('Button { onClicked: { statusText.text = "Saved" } }', ["Saved"]),
        ('function f() { label.text = "Open" }', ["Open"]),
        ('function f() { return "Alpha" }', ["Alpha"]),
        ('Button { onClicked: toast.show("Failed") }', ["Failed"]),
        ('Connections { function onFoo() { toast.show("Failed") } }', ["Failed"]),
        ('Button { onClicked: { text: "x" } }', ["x"]),
        ('onClicked: bridge.select("users")', ["users"]),
        ('Keys.onPressed: bridge.go("x")', ["x"]),
        ('x = "Open"', ["Open"]),
        ('text: "kΩ"', ["kΩ"]),
        ('text: "é"', ["é"]),
        ('text: "V" // lint-ok:', ["V"]),  # the reason is required
        ('text: "V" // lint-ok', ["V"]),
        # the second review's must-fix: enum-like names do not hide real text
        (
            'Item { property string name: "Sample A"; Text { text: name } }',
            ["Sample A"],
        ),
        ('property string key: "Hello World"', ["Hello World"]),
        ('property string type: "Hello"', ["Hello"]),
        (
            'ListModel { ListElement { name: "Alice" } ListElement { name: "Bob" } }',
            ["Alice", "Bob"],
        ),
        ('ComboBox { model: [ { name: "Alice" } ]; textRole: "name" }', ["Alice"]),
        ('onX: { var o = { type: "Hello" } }', ["Hello"]),
        ('ListElement { role: "Admin user" }', ["Admin user"]),
        ('Rectangle { state: ok ? "run" : "Run now" }', ["Run now"]),
        ('root.state = "Run now"', ["Run now"]),
        ('Transition { from: "Idle state"; to: "running" }', ["Idle state"]),
        # custom state-like properties are not technical: use an enum
        ('property string mode: "edit"', ["edit"]),
        ('text: n.toFixed(2) + " V"', [" V"]),
        (
            'Text { text: "#bad" }',
            ["#bad"],
        ),  # a hex-looking word outside a colour context
        ('text: "#add"', ["#add"]),
        ('Text { text: "Hello"; tip: "World" }', ["Hello", "World"]),
        ('objectName: "a"\n  text: "Hello"', ["Hello"]),
        ('source: foo("a", "b"); text: "Hello"', ["Hello"]),
        ("x.setText('Hello')", ["Hello"]),
        # a waiver needs a reason of 8 characters, on its own line, outside strings and block comments
        ('text: "V" // lint-ok: -', ["V"]),
        ('text: "V" // lint-ok:x', ["V"]),
        ('text: "V" // lint-ok:\t.', ["V"]),
        ('text: "V" // lint-ok: seven', ["V"]),
        ('// lint-ok: unit symbol here\ntext: "V"', ["V"]),
        ('text: "V" /* lint-ok: unit symbol here */', ["V"]),
        ('text: "V // lint-ok: unit symbol here"', ["V // lint-ok: unit symbol here"]),
        ('text: "V"\ntip: "W" // lint-ok: unit symbol here', ["V"]),
        ('Rectangle { id: r; text: "x" }', ["x"]),
    ],
)
def test_untranslated_caught(source, expected):
    assert [lit for _, lit in rules.untranslated(source)] == expected


@pytest.mark.parametrize(
    "source",
    [
        'text: qsTr("Open")',
        'text: qsTr("Open", "button")',
        'text: qsTr("Open %1").arg(name)',
        'text: QT_TR_NOOP("Open")',
        'text: qsTranslate("ctx", "Open")',
        'text: QT_TRANSLATE_NOOP("ctx", "Open")',
        'text: qsTr(\n  "Open"\n)',
        'objectName: "usersList"',
        'source: "icons/x.svg"',
        'source: ok\n  ? "a.svg"\n  : "b.svg"',
        'font.family: "Inter"',
        'font.styleName: "Bold"',
        'textRole: "name"',
        'state: "editing"',
        'ListElement { kind: "line"; tone: "warning" }',
        'text: "%1 › %2"',
        'text: ""',
        'text: "›"',
        r'text: "\n"',
        "import QtQuick.Controls as Controls",
        'import "components"',
        "pragma Singleton",
        "id: usersList",
        'visible: mode === "edit"',
        'enabled: mode != "view"',
        'if (mode !== "view") {}',
        'if ("view" == mode) {}',
        'function f() { switch (m) {\n case "a": return 1\n default: return 2 } }',
        'text: model["label"]',
        'console.log("Open")',
        'function f() { console.warn("Open", "now") }',
        'text: Qt.formatDate(d, "dd MMM yyyy")',
        'text: Qt.formatTime(t, "hh:mm")',
        'text: Qt.formatDateTime(t, "dd MMM")',
        'text: d.toLocaleString(Qt.locale(), "dd MMM yyyy")',
        'text: d.toLocaleDateString(loc, "ddd")',
        'text: "V" // lint-ok: unit symbol',
        'text: "kΩ" // lint-ok: unit symbol, not words',
        'text: "#123"',
        'Text { text: "#" + (index + 1) }',
        'color: "transparent"',
        'color: ok ? "transparent" : Theme.accent',
        'color: "#abc"',  # a hex colour in a colour context is never text
        'text: "red"',  # the colour check owns these
        'ListElement { swatch: "red" }',
        'property var accent: "red"',
        # the second review's ordinary QML
        'root.state = "run"',
        'view.state = "idle"',
        'ListElement { kind: "line" }',
        'Item { property string name: "sample-a" }',
        'State { name: "running"; when: x }',
        'Transition { from: "idle"; to: "running" }',
        'Transition { from: "*"; to: "idle" }',
        'text: Qt.createComponent("A.qml")',
        'x: Qt.resolvedUrl("a.qml")',
        'Qt.openUrlExternally("https://x.org")',
        "x: Qt.binding(function() { return 1 })",
        'x: s.indexOf("a")',
        'x: s.lastIndexOf("a")',
        'x: s.startsWith("http")',
        'x: s.endsWith(".svg")',
        'x: s.includes("ab")',
        'x: s.replace("a", "b")',
        'x: s.split(",x")',
        'x: list.join(", x")',
        'x: o.hasOwnProperty("x")',
        'x: m.setProperty(0, "name", "x")',
        'x: m.get(0)["label"]',
        'text: "V" // lint-ok: unit symbol, text',
        'text: "V" // lint-ok:     eight ch',
        'Text { text: "Hello"; tip: "World" } // lint-ok: both are test data',
        'color: "red"',  # for the colour check, not this one
        'property color accent: "red"',
        'palette.window: "white"',
        "text: Theme.title",
        'Text { text: qsTr("A") } // text: "Open"',
        '/* text: "Open" */',
    ],
)
def test_untranslated_fine(source):
    assert rules.untranslated(source) == [], source


def test_untranslated_reports_line_numbers_and_multiline_qstr():
    source = 'Column {\n  Text {\n    text: qsTr(\n      "Open"\n    )\n    title: "Bad"\n  }\n}\n'
    assert rules.untranslated(source) == [(6, "Bad")]


def test_untranslated_keeps_going_after_a_multiline_technical_value():
    source = 'Item {\n  source: ok\n    ? "a.svg"\n    : "b.svg"\n  text: "Bad"\n}\n'
    assert rules.untranslated(source) == [(5, "Bad")]


def test_theme_is_clean_for_untranslated():
    source = (
        "QtObject {\n"
        '  property string scheme: "system"\n'
        '  readonly property bool dark: scheme === "dark"\n'
        '    || (scheme === "system" && Application.styleHints.colorScheme === Qt.ColorScheme.Dark)\n'
        '  readonly property color surface: dark ? "#12161d" : "#f6f8fb"\n'
        '  readonly property color text: dark ? "#e6eaf0" : "#1b2330"\n'
        '  readonly property color accent: dark ? "#5b8cff" : "#2563eb"\n'
        "}\n"
    )
    assert rules.untranslated(source) == []
    assert (
        len(rules.colour_violations(source)) == 6
    )  # the colour test leaves the theme out by path


# --- the real files ---

QML_FILES = sorted(rules.QML_DIR.rglob("*.qml")) if rules.QML_DIR.is_dir() else []
FILE_CASES = [
    pytest.param(p, id=p.relative_to(rules.QML_DIR).as_posix()) for p in QML_FILES
] or [pytest.param(None, id="no-qml-files")]


def in_theme(path: Path) -> bool:
    """Only files under QML_DIR/NanoApp/Theme may name colours."""
    return path.is_relative_to(rules.QML_DIR / "NanoApp" / rules.THEME_PART)


def test_the_real_files_are_where_the_checks_look():
    """Without this, a wrong QML_DIR would make every per-file test below pass with nothing to check."""
    assert rules.QML_DIR.is_dir(), rules.QML_DIR
    assert (rules.QML_DIR / "NanoApp" / "Screens" / "Main.qml").is_file()
    theme = rules.QML_DIR / "NanoApp" / rules.THEME_PART
    assert theme.is_dir(), f"no folder {theme}"
    assert any(theme.glob("*.qml"))
    # The exemption is one folder only: no other folder of that name may hide colours.
    assert [p for p in rules.QML_DIR.rglob(rules.THEME_PART) if p.is_dir()] == [theme]
    assert any(in_theme(p) for p in QML_FILES)
    assert not in_theme(rules.QML_DIR / "NanoApp" / "Screens" / "Theme" / "X.qml")


@pytest.mark.parametrize("path", FILE_CASES)
def test_no_colour_outside_the_theme(path):
    if path is None or in_theme(path):
        return
    found = rules.colour_violations(path.read_text(encoding="utf-8"))
    assert found == [], f"{path.name}: colours must come from the theme"


@pytest.mark.parametrize("path", FILE_CASES)
def test_no_untranslated_text(path):
    if path is None:
        return
    found = rules.untranslated(path.read_text(encoding="utf-8"))
    assert found == [], f"{path.name}: wrap these texts in qsTr"
