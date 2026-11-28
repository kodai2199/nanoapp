"""Tests of the QML and translation checks (M4 spec, "How the look is kept honest").

The first half tests each check on small sources; the second half runs them on the real QML and
translation files of the app.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

# `--import-mode=importlib` does not put this folder on sys.path, so the helper is loaded by path.
_spec = importlib.util.spec_from_file_location(
    "qml_rules", Path(__file__).with_name("qml_rules.py")
)
assert _spec is not None and _spec.loader is not None
rules = importlib.util.module_from_spec(_spec)
sys.modules["qml_rules"] = rules
_spec.loader.exec_module(rules)

# Step 10 of the M4 plan flips this when app_en.ts, app_it.ts and their .qm exist.
TRANSLATIONS_READY = False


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
        ('property string status: "idle"', ["idle"]),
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


# --- tr_strings / tr_messages ---


def test_tr_strings():
    source = (
        'a: qsTr("Open")\n'
        "b: qsTr('Close') + other\n"
        'c: qsTr("Say \\"hi\\"\\n", "ctx")\n'
        'd: qsTr( "Spaced" )\n'
        'e: QT_TR_NOOP("Marked")\n'
        'f: "qsTr(\\"Not a call\\")"\n'
        '// g: qsTr("Commented")\n'
        'h: tr("Other")\n'
        'i: qsTranslate("Ctx", "Named")\n'
        'j: QT_TRANSLATE_NOOP("Ctx2", "Named2")\n'
    )
    assert rules.tr_strings(source) == {
        "Open",
        "Close",
        'Say "hi"\n',
        "Spaced",
        "Marked",
        "Named",
        "Named2",
    }


def test_tr_messages_name_their_context():
    source = (
        'a: qsTr("Open")\n'
        'b: qsTranslate("Shared", "Close")\n'
        'c: QT_TRANSLATE_NOOP("Other", "Hi")\n'
        'd: QT_TR_NOOP("Noop")\n'
    )
    assert rules.tr_messages(source, "Main") == {
        ("Main", "Open"),
        ("Shared", "Close"),
        ("Other", "Hi"),
        ("Main", "Noop"),
    }


# --- ts_messages / translation_problems ---


def write_contexts(path: Path, language: str, contexts: dict[str, str]) -> None:
    body = "".join(
        f"<context><name>{name}</name>{messages}</context>"
        for name, messages in contexts.items()
    )
    path.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE TS>\n'
        f'<TS version="2.1" language="{language}">{body}</TS>\n',
        encoding="utf-8",
    )


def write_ts(path: Path, language: str, messages: str, context: str = "A") -> None:
    write_contexts(path, language, {context: messages})


def message(
    source: str, translation: str = "", kind: str = "", numerus: bool = False
) -> str:
    attr = f' type="{kind}"' if kind else ""
    body = f"<translation{attr}>{translation}</translation>"
    if numerus:
        return f'<message numerus="yes"><source>{source}</source>{body}</message>'
    return f"<message><source>{source}</source>{body}</message>"


def forms(*texts: str) -> str:
    return "".join(f"<numerusform>{t}</numerusform>" for t in texts)


@pytest.fixture
def tree(tmp_path):
    """A QML folder (A.qml uses Open and Close) and complete translations with their .qm files."""
    qml = tmp_path / "qml"
    qml.mkdir()
    (qml / "A.qml").write_text('Item { text: qsTr("Open"); title: qsTr("Close") }\n')
    i18n = tmp_path / "i18n"
    i18n.mkdir()
    write_ts(i18n / "app_en.ts", "en", message("Open") + message("Close"))
    write_ts(
        i18n / "app_it.ts",
        "it_IT",
        message("Open", "Apri") + message("Close", "Chiudi"),
    )
    for lang in ("en", "it"):
        (i18n / f"app_{lang}.qm").write_bytes(b"qm")
    return qml, i18n


def test_ts_messages(tmp_path):
    ts = tmp_path / "x.ts"
    write_ts(
        ts,
        "it_IT",
        message("A", "a")
        + message("B", "", "unfinished")
        + message("C", "c", "vanished")
        + message("D", "d", "obsolete")
        + message("E %n", forms("uno", "molti"), numerus=True),
    )
    assert rules.ts_messages(ts) == {
        "A": ("a", True),
        "B": ("", False),
        "E %n": ("uno", True),
    }


def test_complete_translations_have_no_problems(tree):
    assert rules.translation_problems(*tree) == []


def test_missing_string_in_one_file(tree):
    qml, i18n = tree
    (qml / "B.qml").write_text('Item { text: qsTr("New") }\n')
    problems = rules.translation_problems(qml, i18n)
    assert any("app_en.ts" in p and "'New'" in p for p in problems)
    assert any("app_it.ts" in p and "'New'" in p for p in problems)


def test_same_text_in_two_files_needs_both_contexts(tree):
    qml, i18n = tree
    (qml / "B.qml").write_text('Item { text: qsTr("Close") }\n')
    problems = rules.translation_problems(qml, i18n)
    assert len(problems) == 2
    assert all("'Close' of B" in p for p in problems)
    for lang, text in (("en", ""), ("it", "Chiudi")):
        write_contexts(
            i18n / f"app_{lang}.ts",
            "en" if lang == "en" else "it_IT",
            {
                "A": message("Open", "Apri" if text else "") + message("Close", text),
                "B": message("Close", text),
            },
        )
    assert rules.translation_problems(qml, i18n) == []


def test_message_left_in_a_context_that_no_longer_uses_it(tree):
    qml, i18n = tree
    (qml / "A.qml").write_text('Item { text: qsTr("Open") }\n')
    (qml / "B.qml").write_text('Item { text: qsTr("Close") }\n')
    problems = rules.translation_problems(qml, i18n)
    assert any("'Close' of A" in p and "no QML file uses" in p for p in problems)
    assert any("'Close' of B" in p and "lacks" in p for p in problems)


def test_qsTranslate_uses_its_own_context(tree):
    qml, i18n = tree
    (qml / "A.qml").write_text(
        'Item { text: qsTr("Open"); title: qsTranslate("Shared", "Close") }\n'
    )
    assert any("'Close'" in p for p in rules.translation_problems(qml, i18n))
    write_contexts(
        i18n / "app_en.ts", "en", {"A": message("Open"), "Shared": message("Close")}
    )
    write_contexts(
        i18n / "app_it.ts",
        "it_IT",
        {"A": message("Open", "Apri"), "Shared": message("Close", "Chiudi")},
    )
    assert rules.translation_problems(qml, i18n) == []


def test_unfinished_and_empty_italian(tree):
    qml, i18n = tree
    write_ts(
        i18n / "app_it.ts",
        "it_IT",
        message("Open", "Apri", "unfinished") + message("Close", ""),
    )
    problems = rules.translation_problems(qml, i18n)
    assert len(problems) == 2
    assert all("app_it.ts" in p and "not translated" in p for p in problems)


def test_english_may_stay_unfinished(tree):
    qml, i18n = tree
    write_ts(
        i18n / "app_en.ts", "en", message("Open", "", "unfinished") + message("Close")
    )
    assert rules.translation_problems(qml, i18n) == []


def test_vanished_messages_are_ignored(tree):
    qml, i18n = tree
    extra = message("Gone", "Via", "vanished") + message("Old", "Vecchio", "obsolete")
    write_ts(i18n / "app_en.ts", "en", message("Open") + message("Close") + extra)
    write_ts(
        i18n / "app_it.ts",
        "it_IT",
        message("Open", "Apri") + message("Close", "Chiudi") + extra,
    )
    assert rules.translation_problems(qml, i18n) == []


def test_unused_message(tree):
    qml, i18n = tree
    write_ts(
        i18n / "app_it.ts",
        "it_IT",
        message("Open", "Apri")
        + message("Close", "Chiudi")
        + message("Old", "Vecchio"),
    )
    problems = rules.translation_problems(qml, i18n)
    assert len(problems) == 1
    assert "app_it.ts" in problems[0] and "'Old'" in problems[0]


def test_missing_qm(tree):
    qml, i18n = tree
    (i18n / "app_it.qm").unlink()
    problems = rules.translation_problems(qml, i18n)
    assert problems == ["app_it.qm is missing: compile app_it.ts"]


def test_missing_ts_file(tree):
    qml, i18n = tree
    (i18n / "app_it.ts").unlink()
    assert any(
        "app_it.ts is missing" in p for p in rules.translation_problems(qml, i18n)
    )


def test_malformed_ts_is_a_problem_not_an_error(tree):
    qml, i18n = tree
    (i18n / "app_it.ts").write_text("<TS><context>", encoding="utf-8")
    problems = rules.translation_problems(qml, i18n)
    assert len(problems) == 1 and "app_it.ts is not valid XML" in problems[0]


PLURAL = "%n run(s)"


@pytest.fixture
def plural_tree(tmp_path):
    qml = tmp_path / "qml"
    qml.mkdir()
    (qml / "A.qml").write_text(f'Item {{ text: qsTr("{PLURAL}", "", n) }}\n')
    i18n = tmp_path / "i18n"
    i18n.mkdir()
    for lang in ("en", "it"):
        (i18n / f"app_{lang}.qm").write_bytes(b"qm")
    return qml, i18n


def test_english_plural_needs_its_forms(plural_tree):
    qml, i18n = plural_tree
    write_ts(
        i18n / "app_it.ts",
        "it_IT",
        message(PLURAL, forms("%n corsa", "%n corse"), numerus=True),
    )
    for bad in (
        message(PLURAL, forms("", ""), numerus=True),
        message(PLURAL, forms("%n run", ""), numerus=True),
        message(PLURAL, forms("%n run"), numerus=True),
        message(PLURAL, "%n run"),
    ):
        write_ts(i18n / "app_en.ts", "en", bad)
        assert any("lacks forms" in p for p in rules.translation_problems(qml, i18n))
    write_ts(
        i18n / "app_en.ts",
        "en",
        message(PLURAL, forms("%n run", "%n runs"), numerus=True),
    )
    assert rules.translation_problems(qml, i18n) == []


def test_italian_plural_needs_every_form(plural_tree):
    qml, i18n = plural_tree
    write_ts(
        i18n / "app_en.ts",
        "en",
        message(PLURAL, forms("%n run", "%n runs"), numerus=True),
    )
    for bad in (
        message(PLURAL, forms("%n prova", ""), numerus=True),
        message(PLURAL, forms("%n prova"), numerus=True),
        message(PLURAL, forms("", ""), numerus=True),
    ):
        write_ts(i18n / "app_it.ts", "it_IT", bad)
        problems = rules.translation_problems(qml, i18n)
        assert any("app_it.ts" in p and "lacks forms" in p for p in problems), bad
    write_ts(
        i18n / "app_it.ts",
        "it_IT",
        message(PLURAL, forms("%n prova", "%n prove"), numerus=True),
    )
    assert rules.translation_problems(qml, i18n) == []


def test_nothing_to_translate_and_no_folder(tmp_path):
    qml = tmp_path / "qml"
    qml.mkdir()
    (qml / "A.qml").write_text("Item { text: Theme.title }\n")
    assert rules.translation_problems(qml, tmp_path / "i18n") == []
    assert rules.translation_problems(tmp_path / "nowhere", tmp_path / "i18n") == []


def test_texts_but_no_folder(tmp_path):
    qml = tmp_path / "qml"
    qml.mkdir()
    (qml / "A.qml").write_text('Item { text: qsTr("Open") }\n')
    assert rules.translation_problems(qml, tmp_path / "i18n")


# --- stale_qm ---


@pytest.fixture
def lrelease():
    try:
        return rules._find_lrelease()
    except rules.ToolMissing:
        pytest.skip("pyside6-lrelease not found")


def test_stale_qm_with_a_real_lrelease(tmp_path, lrelease):
    ts = tmp_path / "app_it.ts"
    write_ts(ts, "it_IT", message("Open", "Apri"))
    assert rules.stale_qm(tmp_path) == ["app_it.qm is missing: compile app_it.ts"]

    subprocess.run(
        [lrelease, str(ts), "-qm", str(tmp_path / "app_it.qm")],
        check=True,
        capture_output=True,
    )
    assert rules.stale_qm(tmp_path) == []

    write_ts(ts, "it_IT", message("Open", "Aprire"))
    problems = rules.stale_qm(tmp_path)
    assert len(problems) == 1 and "out of date" in problems[0]


def test_stale_qm_without_a_folder(tmp_path):
    assert rules.stale_qm(tmp_path / "nowhere") == []


def test_stale_qm_tool_missing(tmp_path, monkeypatch):
    (tmp_path / "app_it.ts").write_text("<TS/>")
    monkeypatch.setattr(rules.sys, "executable", str(tmp_path / "python"))
    monkeypatch.setattr(rules.shutil, "which", lambda name: None)
    with pytest.raises(rules.ToolMissing):
        rules.stale_qm(tmp_path)


# --- the real files ---

QML_FILES = sorted(rules.QML_DIR.rglob("*.qml")) if rules.QML_DIR.is_dir() else []
FILE_CASES = [
    pytest.param(p, id=p.relative_to(rules.QML_DIR).as_posix()) for p in QML_FILES
] or [pytest.param(None, id="no-qml-files")]


def in_theme(path: Path) -> bool:
    """Only files under QML_DIR/NanoApp/Theme may name colours."""
    return path.is_relative_to(rules.QML_DIR / "NanoApp" / rules.THEME_PART)


def has_qml_texts() -> bool:
    return bool(rules._qml_messages(rules.QML_DIR))


# Until step 10 writes the translations, texts in the QML without an i18n folder are expected.
WAITING = not TRANSLATIONS_READY and not rules.I18N_DIR.is_dir() and has_qml_texts()
translations_wait = pytest.mark.xfail(
    WAITING, strict=False, reason="translations arrive in step 10"
)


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


@translations_wait
def test_translations_are_complete():
    assert rules.translation_problems(rules.QML_DIR, rules.I18N_DIR) == []


def test_compiled_translations_are_current():
    if not TRANSLATIONS_READY and not rules.I18N_DIR.is_dir():
        pytest.skip("translations arrive in step 10")
    assert rules.I18N_DIR.is_dir(), (
        "TRANSLATIONS_READY is set but there is no i18n folder"
    )
    try:
        problems = rules.stale_qm(rules.I18N_DIR)
    except rules.ToolMissing:
        pytest.skip("pyside6-lrelease not found")
    assert problems == []
